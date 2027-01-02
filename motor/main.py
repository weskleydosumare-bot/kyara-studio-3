"""Serviço local de captura, conferência e integração da Kyara Studio."""
import json,logging,os,sys,threading,time,re,queue
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass,replace
from math import ceil
from pathlib import Path
from subprocess import SubprocessError
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
from uuid import uuid4
import config
from channel import catalog,catalog_live_ids,merge_catalogs,parse,live_slot,archived_frame,CHANNELS,DATE,ZONE
from stream_capture import (
    ConsultaYouTubeRestrita, EntregaVideoRestrita, ErroCaptura, Midia, SinalDeVideoPerdido, TempoConsultaYouTube,
    TransmissaoEncerrada, VerificacaoYouTubeNecessaria, capturar, encerrar_consultas, resolver, suporta_previa_hls,
    url_da_live, url_do_video,
)
from preview import Previa
from obs_updater import StudioOBS, SCENES
from programa import ProgramProof, write_atomic
from voice_runtime import preparar_voz
from board import Board, Verify, OcrAudit
from detector import normalizar,EXTENSO,NUMEROS_PT

logging.basicConfig(level=logging.WARNING,format="%(asctime)s %(message)s")
logging.getLogger("obsws_python").setLevel(logging.CRITICAL)
log=logging.getLogger("kyara")
http=build_opener(ProxyHandler({}))
state={}
placar=''
changed=threading.Event()
whisper=None
active=threading.Event()
historical=queue.Queue(maxsize=12)
proof=ProgramProof(config.PASTA.parent/'guardian-programa')
INTERVALOS_RESTRICAO_YOUTUBE = (15, 30, 60)
VALIDADE_LIVES_CATALOGO = 330
live_catalog=None


@dataclass(frozen=True)
class ConsultaEmEspera:
    until: float
    next_index: int
    verification: bool


class EsperaYouTube:
    """Coordena as recusas de consulta do leitor e da conferência de gravações."""
    def __init__(self):
        self.lock=threading.Lock()
        self.channels={}

    def pending(self,channel,now):
        with self.lock:
            wait=self.channels.get(channel)
            if wait and now<wait.until:
                return wait

    def refused(self,channel,error,now):
        verification=isinstance(error,VerificacaoYouTubeNecessaria)
        with self.lock:
            previous=self.channels.get(channel)
            if previous and now<previous.until:
                wait=replace(previous,verification=True) if verification and not previous.verification else previous
            else:
                index=previous.next_index if previous else 0
                delay=INTERVALOS_RESTRICAO_YOUTUBE[index]
                next_index=min(index+1,len(INTERVALOS_RESTRICAO_YOUTUBE)-1)
                wait=ConsultaEmEspera(now+delay,next_index,verification)
            self.channels[channel]=wait
            return wait

    def resolved(self,channel):
        with self.lock:
            self.channels.pop(channel,None)


def send(**data):
    req=Request(url+'/api/worker',json.dumps(data,ensure_ascii=False).encode(),
                {'Content-Type':'application/json','X-Kyara':token})
    try:
        with http.open(req,timeout=3) as response:
            info=True if response.status==204 else json.load(response)
        if data.get('Result') or data.get('Last') or data.get('LiveRounds'):changed.set()
        return info
    except HTTPError as e:
        if e.code==403:
            encerrar_consultas()
            os._exit(1)
        if e.code==409:return None
        raise

def report(key,value,**data):
    return send(Key=key,Value=value,Ack='Schedule' not in data,**data)

def status(key,value,**data):
    try:
        return report(key,value,**data)
    except OSError as exc:
        log.warning('Estado %s %s',key,type(exc).__name__)

def watching(channel,capture_id=None):
    snapshot=state
    p=snapshot['prefs']
    return (p['Running'] and p['Channel']==channel
            and (capture_id is None or snapshot.get('captureID','')==capture_id))

def capture_status(channel,capture_id,key,value,**data):
    return status(key,value,Channel=channel,CaptureID=capture_id or '',**data)

def heartbeat(notify,key,interval=5):
    """Marca progresso da própria rotina, sem confundir live ausente com travamento."""
    due=0
    def pulse():
        nonlocal due
        now=time.monotonic()
        if now>=due and notify(key,'') is not None:due=now+interval
    return pulse

def ordered(preferred):
    return [preferred]+[ch for ch in CHANNELS if ch!=preferred]

def live_order(preferred,snapshot):
    """Reserva as primeiras consultas para a preferência e os vídeos da dupla."""
    # O CanalFelicidadeJB ainda depende de escolha explícita para o OCR ao vivo.
    channels=[c for c in ordered(preferred) if c!='@CanalFelicidadeJB' or c==preferred]
    priority=[preferred]
    for slot in (snapshot.get('focus'),snapshot.get('pair')):
        if not slot or not url_do_video(slot.get('Video')) or slot.get('Day')!=snapshot.get('day'):
            continue
        source=slot.get('Source','')
        for channel in channels:
            if source=='Canal · '+channel and channel not in priority:
                priority.append(channel)
    return priority+[channel for channel in channels if channel not in priority]


def complete(slot):
    return len({r['Prize'] for r in state['results'] if r['Name']==slot['Name'] and r['Day']==slot['Day']})==7

def ocr_complete(slot):
    return len({r['Prize'] for r in state['results'] if r['Name']==slot['Name']
                and r['Day']==slot['Day'] and r.get('Origin','').startswith(('OCR','Arquivo do canal'))})==7

def refresh_catalogs(channel,today,capture_id):
    global live_catalog
    catalogs={}
    key=(channel,today,capture_id)
    cached=live_catalog
    lives=cached[1].copy() if cached and cached[0]==key else {}
    stop=threading.Event()
    # Durante a leitura ao vivo, consultar menos vídeos recentes libera rede e CPU
    # para os quadros e para a troca de canal. A agenda anterior segue preservada.
    max_entries=12 if active.is_set() else 45
    def current():
        return watching(channel,capture_id) and state['day']==today
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(catalog,c,parada=stop,max_entries=max_entries):c for c in ordered(channel)}
        pending=set(futures)
        try:
            while pending and current():
                done,pending=wait(pending,timeout=.2,return_when=FIRST_COMPLETED)
                for job in done:
                    if not current():return 0
                    c=futures[job]
                    try:
                        entries=job.result()
                        slots=[parse(e.get('title'),e.get('id')) for e in entries]
                        daily=sum(1 for a in slots if a and a['Day']==today)
                        catalogs[c]=entries
                        # Uma resposta válida pode orientar o leitor antes que os outros canais respondam.
                        lives[c]=(time.monotonic()+VALIDADE_LIVES_CATALOGO,catalog_live_ids(entries))
                        live_catalog=key,lives.copy()
                        label=f'{daily} anúncios hoje'
                    except Exception as exc:
                        log.warning('Agenda %s %s',c,type(exc).__name__)
                        label='Sem resposta'
                    capture_status(channel,capture_id,'channel'+str(CHANNELS.index(c)),label)
        finally:
            stop.set()
            for job in pending:job.cancel()
    if not current():return 0
    result=merge_catalogs({c:catalogs[c] for c in ordered(channel) if c in catalogs},today)
    response=capture_status(channel,capture_id,'agenda',f'{len(catalogs)}/{len(CHANNELS)} canais consultados',Schedule=result)
    if not response:return 15
    for slot in sorted(response['slots'],key=complete):
        if (slot['Day']==today and slot['Video'] and not ocr_complete(slot)
            and slot_time(slot)<time.time()-1200 and not historical.full()):
            historical.put_nowait((channel,capture_id,slot))
    return 300 if len(catalogs)==len(CHANNELS) else 60

def refresh():
    due=0
    previous=None
    while True:
        snapshot=state
        key=snapshot['prefs']['Channel'],snapshot['day'],snapshot.get('captureID','')
        if not snapshot['prefs']['Running'] or (previous==key and time.time()<due):
            time.sleep(1)
            continue
        previous=key
        try:delay=refresh_catalogs(*key)
        except (OSError,ValueError,KeyError) as exc:
            log.warning('Agenda: %s',type(exc).__name__)
            delay=15
        due=time.time()+delay

def store(channel,slot,prize,number,origin,capture_id=None,preview_id='',*,live_rounds=None,review=None):
    if not watching(channel,capture_id) or slot['Day']!=state['day']:return
    focus={'LiveRounds':live_rounds} if live_rounds else {}
    confirmation={'Op':'reconcile-result','ExpectedNumber':number,'ExpectedPending':review} if review is not None else {}
    return send(Channel=channel,CaptureID=capture_id or '',PreviewID=preview_id,Ack=True,
                Result={**slot,'Prize':prize,'Number':number,'Origin':origin},**focus,**confirmation)

def publish(channel,slot,check,hits,archive=False,*,capture_id=None,preview_id='',live_rounds=None):
    accepted=[]
    for prize,number,origin in hits:
        snapshot=state
        review=None
        if any(r['Day']==slot['Day'] and r['Name']==slot['Name'] and r['Prize']==prize and r['Number']==number
               for r in snapshot['results']):
            if preview_id and not archive:
                review=next((r['Number'] for q in snapshot.get('pending',()) if (r:=q['Result'])['Day']==slot['Day']
                             and r['Name']==slot['Name'] and r['Prize']==prize),None)
            if review is None:
                accepted.append((prize,number,origin))
                continue
        options={'review':review} if review is not None else {}
        for delay in (0,.25,.75):
            if delay:time.sleep(delay)
            try:
                response=store(channel,slot,prize,number,'Arquivo do canal' if archive else origin,
                               capture_id,preview_id,live_rounds=live_rounds,**options)
            except OSError as exc:
                log.warning('Publicação OCR %s %s',slot['Name'],type(exc).__name__)
                continue
            if response is not None:
                accepted.append((prize,number,origin))
                live_rounds=None
                break
            # A central recusou a posição ou o leitor mudou de rodada/canal.
            check.sent.discard((prize,number))
            break
        else:
            check.sent.discard((prize,number))
    return accepted

def targets(slot,reader):
    from board import PAIRED
    if slot['Day']!=state['day']:return []
    daily={s['Name']:s for s in state['slots'] if s['Day']==slot['Day']}
    primary=daily.get(slot['Name'],slot)
    result=[primary]
    if (CHANNELS.index(reader) in PAIRED or reader in (CHANNELS[2],CHANNELS[5])) and not slot['Name'].startswith('LOOK'):
        pair=daily.get('LOOK '+primary['Time'][:2])
        if pair and abs(slot_time(primary)-slot_time(pair))<=600:result.append(pair)
    return result

def live_targets(slot,snapshot):
    from datetime import datetime
    today=slot['Day']
    names=('PPT','PTM','PT','PTV','PTN','COR','FEDERAL')+tuple(f'LOOK {hour:02d}' for hour in range(24))
    daily={s['Name']:s for s in snapshot['slots'] if s['Day']==today}
    clock=datetime.fromtimestamp(time.time(),ZONE).strftime('%H:%M')
    candidates=[
        dict(daily.get(name,dict(Name=name,Time=clock,Day=today)),
             Video=slot['Video'],Source=slot.get('Source','Canal'))
        for name in names
    ]
    if slot.get('OCRHeader'):
        return candidates
    look=slot['Name'].startswith('LOOK ')
    others=[s for s in candidates if s['Name']!=slot['Name']]
    return [slot]+sorted(others,key=lambda s:s['Name'].startswith('LOOK ')==look)

def live_priority():
    # A reserva para a rodada começa na preparação. A live pode chegar fora dela.
    return active.is_set() or (state.get('mode','auto')=='auto' and state.get('stage') in ('Preparação','Apuração'))


class ArchiveStop:
    """Interrompe yt-dlp e FFmpeg de arquivo, inclusive durante a consulta."""
    def __init__(self,channel,capture_id,day):
        self.channel,self.capture_id,self.day=channel,capture_id,day
        self.interrupted=False

    def current(self):
        return state.get('day')==self.day and watching(self.channel,self.capture_id)

    def is_set(self):
        self.interrupted=self.interrupted or not self.current() or live_priority()
        return self.interrupted


def recover_recording(channel,item,reader,frames,*,capture_id=None,stop=None):
    if stop is None:stop=ArchiveStop(channel,capture_id,item['Day'])
    rounds=targets(item,reader)
    checks={slot['Name']:Verify(slot['Name']) for slot in rounds}
    audit=OcrAudit()
    for index,frame in enumerate(frames):
        if stop.is_set():break
        area=state['prefs']['Crop'] if reader==channel else None
        readings=board.read_all(frame,rounds,area,reader,item)
        if stop.is_set():break
        for slot,(rows,_) in zip(rounds,readings):
            if slot_time(slot)>time.time():continue
            check=checks[slot['Name']]
            hits=list(check.video(rows,index))
            audit.add(slot,publish(channel,slot,check,hits,archive=True,capture_id=capture_id))
        if checks and all(len({prize for prize,_ in check.sent})==7 for check in checks.values()):
            break
    summary=audit.summary(state['results'])
    if summary and not stop.is_set():capture_status(channel,capture_id,'ocrCheck','Gravação · '+summary)
    return {name:len({prize for prize,_ in check.sent}) for name,check in checks.items()}

def recover(espera_youtube=None):
    if espera_youtube is None:espera_youtube=EsperaYouTube()
    finished=set()
    retries={}
    pending={}
    last_capture=None
    while True:
        snapshot=state
        capture=(snapshot['day'],snapshot.get('captureID',''))
        if capture!=last_capture:
            finished.clear()
            retries.clear()
            pending.clear()
            last_capture=capture
        if pending:
            key=min(pending,key=lambda item:pending[item][0])
            due,task=pending[key]
            remaining=due-time.monotonic()
            if remaining<=0:
                del pending[key]
            else:
                try:task=historical.get(timeout=min(remaining,3))
                except queue.Empty:continue
        else:
            task=historical.get()
        channel,capture_id,item=task
        if item['Day']!=state['day']:continue
        reader=item['Source'].split(' · ')[-1]
        key=item['Video'],item['Name']
        if reader not in CHANNELS or key in pending or key in finished or not watching(channel,capture_id) or ocr_complete(item):continue
        while watching(channel,capture_id) and item['Day']==state['day'] and not ocr_complete(item):
            if live_priority():
                time.sleep(2)
                continue
            if wait := espera_youtube.pending(reader,time.monotonic()):
                pending[key]=(wait.until,task)
                break
            stop=ArchiveStop(channel,capture_id,item['Day'])
            try:
                frames=archived_frame(item['Video'],(.96,.94,.92,.89,.84,.78,.70,.60),parada=stop)
                counts=recover_recording(channel,item,reader,frames,capture_id=capture_id,stop=stop)
                if counts.get(item['Name'])==7:finished.add(key)
                if stop.is_set() and key not in finished:continue
                label=' • '.join(f'{name} · {n}/7' for name,n in counts.items())
                capture_status(channel,capture_id,'archive',label or 'Aguardando gravação')
                retries.pop(key,None)
            except Exception as ex:
                if stop.is_set():continue
                attempts=retries.get(key,0)
                now=time.monotonic()
                verification=isinstance(ex,VerificacaoYouTubeNecessaria)
                wait=espera_youtube.refused(reader,ex,now) if verification else None
                if attempts<3:
                    due=now+(30<<attempts)
                    pending[key]=(max(due,wait.until) if wait else due,task)
                    retries[key]=attempts+1
                    label='Gravação · YouTube exige verificação de acesso' if verification else 'Gravação indisponível · nova tentativa'
                    capture_status(channel,capture_id,'archive',label)
                else:
                    capture_status(channel,capture_id,'archive','Gravação indisponível · aguardando atualização das fontes')
                log.warning("Arquivo %s",type(ex).__name__)
            break


def portal_monitor(key,portal):
    from look import get_one
    names={'PPT','PTM','PT','PTV','PTN','COR'}
    reviewed={}
    last_day=None
    while True:
        delay=3
        try:
            snapshot=state
            channel=snapshot['prefs']['Channel']
            capture_id=snapshot.get('captureID','')
            if last_day!=snapshot['day']:
                last_day=snapshot['day']
                reviewed.clear()
            if not watching(channel,capture_id):
                capture_status(channel,capture_id,key,'Pausado')
            else:
                slots={s['Name']:s for s in snapshot['slots'] if s['Day']==snapshot['day'] and
                       (s['Name'].startswith('LOOK ') if key=='look' else s['Name'] in names)}
                saved={(r['Name'],r['Prize']):r for r in snapshot['results']}
                now=time.time()
                due={n:s for n,s in slots.items() if slot_time(s)<=now}
                missing={(n,i) for n in due for i in range(1,8)}-saved.keys()
                to_review={k for k,r in saved.items() if k[0] in due and now-slot_time(due[k[0]])<=5400
                           and r['Origin'].startswith(('OCR','Arquivo do canal'))
                           and reviewed.get(k,('',False))[0]!=r['Number']}
                pending={(r['Name'],r['Prize']):r['Number'] for q in snapshot.get('pending',())
                         if (r:=q['Result'])['Day']==snapshot['day'] and r['Name'] in due}
                confirmations={}
                if missing or to_review or pending:
                    # Lacunas continuam com a primeira página válida. Divergências
                    # exigem concordância por posição entre portais distintos.
                    for source in ('Certo','Fácil','Loterias'):
                        if not (missing or to_review or pending) or not watching(channel,capture_id):break
                        try:
                            body=get_one(source,portal.SOURCES[source])
                            if not body:continue
                            rounds=portal.parse_page(source,body,snapshot['day'])
                        except Exception as ex:
                            log.warning('%s %s %s',key,source,type(ex).__name__)
                            continue
                        for name,prizes in rounds.items():
                            for i,number in sorted(prizes.items()):
                                position=name,i
                                if position in pending:
                                    confirmations.setdefault(position,{})[source]=number
                                    continue
                                if position in to_review and number==saved[position]['Number']:
                                    reviewed[position]=(number,True)
                                    to_review.discard(position)
                                    continue
                                if position not in missing and position not in to_review:continue
                                response=send(Channel=channel,CaptureID=capture_id,Result={**due[name],'Prize':i,'Number':number,
                                    'Origin':('Rio' if key=='rio' else 'LOOK')+' · '+source})
                                if response:
                                    if position in to_review:
                                        reviewed[position]=(saved[position]['Number'],False)
                                        to_review.discard(position)
                                    missing.discard(position)
                for (name,i),sources in confirmations.items():
                    if len(sources)<2 or len(set(sources.values()))!=1 or not watching(channel,capture_id):continue
                    position=name,i
                    send(Op='reconcile-result',Channel=channel,CaptureID=capture_id,Ack=True,
                         Result={**due[name],'Prize':i,'Number':next(iter(sources.values()))},
                         ExpectedNumber=saved.get(position,{}).get('Number',''),ExpectedPending=pending[position],
                         ReviewSources=list(sources))
                count=7*len(due)
                matched=sum(same and pos in saved and saved[pos]['Number']==number
                            for pos,(number,same) in reviewed.items())
                detail=(' · em busca' if missing else '')+(f' · {matched} conferidos após OCR' if matched else '')
                capture_status(channel,capture_id,key,f'{count-len(missing)}/{count} prêmios'+detail if count else 'Aguardando rodada')
                upcoming=[slot_time(s)-time.time() for n,s in slots.items() if n not in due]
                delay=max(.5,min([12 if missing else 30]+upcoming))
        except Exception as ex:
            log.warning("%s %s",key,type(ex).__name__)
            try:report(key,'Falha na consulta · nova tentativa')
            except Exception:pass
        time.sleep(delay)


def voice():
    _,Whisper=preparar_voz()
    return Whisper(config.MODELO_WHISPER,device='cpu',compute_type='int8',cpu_threads=3)

def spoken_prizes(text):
    text=EXTENSO.sub(lambda m:NUMEROS_PT[m.group()],text)
    # "Prêmio 1: 12 34" anuncia uma posição, não o horário 1:12.
    text=re.sub(r'\bpremio\s+[1-7]\s*(?::|[-–—](?=\s*\d{3,5}\b))',';',text)
    # Separar datas e horas antes de agrupar os algarismos de cada leitura.
    text=re.sub(r'\b\d{1,4}(?:\s*[/.]\s*\d{1,4}){2}\b|\b\d{1,2}\s*/\s*\d{1,2}\b',';',text)
    text=re.sub(r'\b\d{1,2}(?: de [a-z]+ de | (?:de )?\d{1,2} (?:de )?)(?:19|20)\d{2}\b',';',text)
    text=re.sub(r'\b\d{1,2}\s*[:h]\s*\d{1,2}(?::\d{2})?h?\b',';',text)
    text=re.sub(r'\b(?:as|das|horario) (?:[01]?\d|2[0-3]) [0-5]\d\b',';',text)
    text=re.sub(r'(?<=\d)[.,](?=\d{3}\b)','',text)
    text=re.sub(r'(?<=\d)\s*[-‐‑–—]\s*(?=\d)','-',text)
    # Preservar milhares e centenas já completas, inclusive em uma lista.
    values=set(re.findall(r'(?<!-)\b[0-9]{3,5}\b(?!-)',text))
    # Examinar a sequência inteira evita aceitar o prefixo de uma enumeração.
    for match in re.finditer(r'\b[0-9]+(?:(?:-|[\s,]+)[0-9]+)*\b',text):
        seq=match[0]
        if re.search(r'\d{3}',seq):continue
        before=text[:match.start()]
        if re.search(r'\b(?:grupos?|premios|datas?|dias?)(?: de)?\s*$',before):continue
        digits=re.sub(r'\D','',seq)
        if len(digits)>4 and re.search(r'\bpremio\s*$',before) and re.match(r'[1-7],',seq):
            seq=seq[2:].lstrip()
            digits=digits[1:]
        # O Whisper pode escrever "4-3-2-1" ou "um dois 3-4". Intervalos
        # misturados com vírgulas e datas com hífen não confirmam prêmios.
        if '-' in seq and not (re.fullmatch(r'\d(?:-\d){3,4}',seq) or
                seq.count('-')==1 and re.fullmatch(r'\d(?:[ -]\d){3}',seq)):continue
        if 3<=len(digits)<=5:values.add(digits)
    return values

def speak(inp,out,stop,*,notify=None):
    global whisper
    if notify is None:notify=report
    try:
        if whisper is None:whisper=voice()
        generic=config.MODO_PLACAR
        language=config.IDIOMA_AUDIO if generic else 'pt'
        if generic:
            from detector import resultados
            pattern=re.compile(config.PADRAO,re.I)
        notify('voice','Ouvindo · 3 s')
        while not stop.is_set():
            try:block,pts=inp.get(timeout=.4)
            except queue.Empty:continue
            if not state['prefs']['Voice']:continue
            seg,_=whisper.transcribe(block,language=language,beam_size=2,vad_filter=True,condition_on_previous_text=False)
            text=normalizar(' '.join(x.text for x in seg))
            if generic:
                out.put((set(resultados(text,pattern,falado=True)),pts))
                continue
            out.put((spoken_prizes(text),pts))
    except Exception as e:
        log.warning("Voz %s",type(e).__name__)
        notify('voice','Falha · OCR continua')

def uses_isolated_capture():
    return os.name=='nt' and getattr(config,'CAPTURA_ISOLADA',True)

def feed(media,video,audio,stop,*,com_audio=True,finished=None,notify=None,preview=None,preview_file=None):
    if uses_isolated_capture() and not (media and media.browser):
        try:
            from capture_worker import feed as independent
            return independent(media,video,audio,stop,com_audio=com_audio,
                finished=finished if finished is not None else stop,
                notify=notify or status,preview_file=preview_file,preview=preview)
        except Exception as exc:
            log.warning('Captura %s',type(exc).__name__)
            (finished if finished is not None else stop).set()
            (notify or status)('youtube','Falha de captura · nova tentativa')
            return
    return feed_local(media,video,audio,stop,com_audio=com_audio,finished=finished,notify=notify,preview=preview)

def feed_local(media,video,audio,stop,*,com_audio=True,finished=None,notify=None,preview=None):
    if notify is None:notify=status
    try:
        import av,numpy as np
        modes=(True,False) if com_audio else (False,)
        last_pts=None
        for use_audio in modes:
            buf=np.empty(0,dtype=np.int16)
            start=None
            received_video=False
            first_pts=None
            # Uma nova sessão do FFmpeg pode voltar a zero. Separe seus quadros
            # da fala já transcrita na sessão anterior.
            offset=0 if last_pts is None else last_pts+15
            try:
                for f in capturar(media,stop,com_audio=use_audio):
                    source_pts=f.time if f.time is not None else 0
                    if first_pts is None:first_pts=source_pts
                    pts=offset+source_pts-first_pts
                    last_pts=pts if last_pts is None else max(last_pts,pts)
                    if isinstance(f,av.VideoFrame):
                        received_video=True
                        at=time.monotonic()
                        frame=f.to_ndarray(format='bgr24')
                        if preview is not None and not stop.is_set():
                            preview(frame)
                        if video.full():
                            try:video.get_nowait()
                            except queue.Empty:pass
                        video.put((frame,pts,at))
                    elif use_audio:
                        if start is None or abs(start+len(buf)/16000-pts)>.2:
                            start=pts
                            buf=np.empty(0,dtype=np.int16)
                        buf=np.concatenate((buf,f.to_ndarray().ravel()))
                        while len(buf)>=48000:
                            if not audio.full():audio.put((buf[:48000].astype(np.float32)/32768,start))
                            start+=3
                            buf=buf[48000:]
            except Exception as ex:
                log.warning("Fim da captura %s",str(ex) if isinstance(ex,ErroCaptura) else type(ex).__name__)
                if stop.is_set():return
                if isinstance(ex,EntregaVideoRestrita) and (not use_audio or len(media.entradas)==1):
                    notify('videoRestricted',str(ex))
                    return
                if (received_video and isinstance(ex,SinalDeVideoPerdido) and not media.local
                        and len(media.entradas)==1 and url_do_video(media.id)):
                    # A faixa de áudio usa a mesma entrada que perdeu o vídeo.
                    # Deixe o supervisor renovar o endereço da transmissão.
                    notify('youtube','Reconectando ao mesmo vídeo')
                    return
                if not use_audio or (received_video and not isinstance(ex,ErroCaptura)):
                    notify('youtube','Falha de captura · nova tentativa')
                    return
            else:
                if not use_audio or received_video:return
            if stop.is_set():return
            notify('voice','Reconectando somente o vídeo' if received_video else 'Áudio indisponível · leitura pela imagem')
    finally:
        (finished if finished is not None else stop).set()

def slot_time(slot):
    from datetime import datetime
    return datetime.fromisoformat(slot['Day']+'T'+slot['Time']+':00-03:00').timestamp()

def identify_live(media,snapshot,*,public_live=False):
    today=snapshot['day']
    slot=live_slot(media.title,media.id,snapshot['slots'],today)
    if slot and slot['Day']==today:
        return slot
    # Um título genérico ou desatualizado só inicia a busca. A data e a
    # rodada precisam aparecer no quadro antes de publicar um prêmio.
    day=DATE.search(media.title or '')
    if day:
        stamp=slot or parse('PT 12:00 '+day[0])
        if not stamp:return None
        if stamp['Day']!=today and not (public_live and stamp['Day']<today):return None
    return dict(Day=today,Name='',Video=media.id,OCRHeader=True)

def select_live(jobs,keep_watching=None):
    if not jobs:return None,0
    preferred=next(iter(jobs))
    pending=set(jobs.values())
    replies={}
    grace=None
    errors=0
    while pending:
        if keep_watching is not None and not keep_watching():return None,errors
        done,pending=wait(pending,timeout=.2,return_when=FIRST_COMPLETED)
        if keep_watching is not None and not keep_watching():return None,errors
        for reader,job in jobs.items():
            if job in done:
                media,slot,error=job.result()
                replies[reader]=(media,slot,reader) if media else None
                errors+=int(error)
        ready=[replies[reader] for reader in jobs if replies.get(reader)]
        if not ready:continue
        identified=next((item for item in ready if not (item[1] and item[1].get('OCRHeader'))),None)
        if identified and (identified[2]==preferred or preferred in replies):
            return identified,errors
        # O preferencial tem uma espera breve. Uma consulta lenta de outro
        # canal não pode bloquear um vídeo que já se confirmou ao vivo.
        now=time.monotonic()
        if grace is None:grace=now+1
        if not pending or now>=grace:return identified or ready[0],errors
    return None,errors

def announced_video(channel,snapshot,recent=(),*,excluded=(),unfinished=False):
    now=time.time()
    slots=(slot for slot in snapshot['slots'] if slot['Day']==snapshot['day']
           and slot.get('Source')=='Canal · '+channel and url_do_video(slot.get('Video'))
           and slot['Video'] not in excluded and (not unfinished or not complete(slot)))
    closest=min(slots,key=lambda slot:(slot['Video'] in recent,abs(slot_time(slot)-now)),default=None)
    if closest:return closest['Video']


def catalog_live_video(reader,snapshot,current_ids,excluded,now):
    cached=live_catalog
    key=(snapshot['prefs']['Channel'],snapshot['day'],snapshot.get('captureID',''))
    if cached is None or cached[0]!=key:
        return None
    expires, videos=cached[1].get(reader,(0,()))
    if now>=expires:
        return None
    choices=[video for video in videos if video not in excluded]
    announced=[video for video in choices if video in current_ids]
    candidates=announced or choices
    if len(candidates)==1:
        return candidates[0]


def browser_playback_enabled(reader,snapshot):
    prefs=snapshot['prefs']
    return (os.name=='nt' and not config.MODO_PLACAR and prefs.get('BrowserPlayback')
            and reader==prefs['Channel'])


def browser_slot(reader,video,snapshot):
    # O anúncio e o ID exato identificam a rodada. Uma live atrasada ainda
    # pode divulgar prêmios, independentemente da hora prevista na agenda.
    # Depois de completa, manter apenas a janela curta já usada na espera.
    now=time.time()
    return next((slot for slot in snapshot['slots']
                 if slot.get('Source')=='Canal · '+reader and slot['Day']==snapshot['day']
                  and slot.get('Video')==video and
                  (not complete(slot) or -1800<=slot_time(slot)-now<=900)),None)


def live_complete(confirmed):
    if not confirmed or not all(complete(slot) for slot in confirmed):
        return False
    focus,pair=state.get('focus'),state.get('pair')
    if focus and pair:
        visible={(slot['Day'],slot['Name']) for slot in (focus,pair)}
        if any((slot['Day'],slot['Name']) in visible for slot in confirmed):
            return complete(focus) and complete(pair)
    return True

def recovery_complete(reader,media,snapshot):
    # Em espera a dupla pode já ter saído do painel. A confirmação da
    # central só vale para o vídeo e o canal efetivamente capturados.
    saved=snapshot.get('completedLive') or {}
    return (not config.MODO_PLACAR and not snapshot.get('resumeLive') and
            (saved.get('Day'),saved.get('Reader'),saved.get('Video'))==(snapshot['day'],reader,media.id))

def preview_path(capture_id,preview_id=''):
    suffix='-'+preview_id if preview_id else ''
    return Path('frame-'+capture_id+suffix+'.jpg')

def save_preview(frame,capture_id,preview_id='',*,target=None):
    import cv2
    target=target or preview_path(capture_id,preview_id)
    temporary=target.with_suffix('.tmp')
    try:
        ok,image=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,85])
        if ok:
            image.tofile(temporary)
            os.replace(temporary,target)
            return True
    except (OSError,cv2.error):
        pass
    return False

def monitor(media,channel,slot,reader,find_replacement=None,*,capture_id=None,preview_id='',
            can_switch=None,accept_video=None,on_no_frame=None,on_first_frame=None):
    import detector
    global placar
    if capture_id is None:capture_id=state.get('captureID','')
    stop,finished=threading.Event(),threading.Event()
    entrega_restrita=None
    def notify(key,value,**data):
        nonlocal entrega_restrita
        if key=='videoRestricted':
            entrega_restrita=value
            return
        if not stop.is_set():return capture_status(channel,capture_id,key,value,PreviewID=preview_id,**data)
    preview_file=preview_path(capture_id,preview_id)
    progress=heartbeat(notify,'readerPulse')
    video,audio,words=queue.Queue(1),queue.Queue(2),queue.Queue()
    generic=config.MODO_PLACAR
    if generic:
        confirm=detector.Confirmador()
        generic_reader=detector.LeitorOCR(re.compile(config.PADRAO,re.I),detector.carregar_area())
    else:
        slot=dict(slot,Video=media.id,Source='Canal · '+reader)
    checks={}
    audit=OcrAudit()
    audit_text=''
    active.set()
    browser=bool(media and media.browser)
    voice=state['prefs']['Voice']
    enabled=voice and not browser
    voice_status='Leitura pela imagem · Chrome' if browser else 'Desativada'
    strict=bool(slot and slot.get('OCRHeader'))
    label='Placar' if generic else 'Identificando quadro' if strict else slot['Name']
    registered=not preview_id
    first_frame=None
    register_at=0
    live_rounds=[]
    tasks=[]
    try:
        capture_options={'com_audio':enabled,'finished':finished,'notify':notify}
        if uses_isolated_capture() and not browser:
            capture_options['preview_file']=preview_file.resolve()
        else:
            preview=Previa(lambda frame:save_preview(frame,capture_id,preview_id))
            capture_options['preview']=preview.receber
            tasks.append(threading.Thread(target=preview.mostrar,args=(stop,),daemon=True))
            if suporta_previa_hls(media):
                tasks.append(threading.Thread(target=preview.acompanhar_hls,args=(media,stop),daemon=True))
        tasks.append(threading.Thread(target=feed,args=(media,video,audio,stop),kwargs=capture_options,daemon=True))
        if enabled:tasks.append(threading.Thread(target=speak,args=(audio,words,stop),kwargs={'notify':notify},daemon=True))
        else:notify('voice',voice_status)
        for t in tasks:t.start()
        while (watching(channel,capture_id) and state['prefs']['Voice']==voice
               and (not browser or browser_playback_enabled(reader,state))
               and (first_frame is not None or not finished.is_set() or not video.empty())):
            progress()
            if not registered:
                # Só trocar a sessão da central com vídeo recente. O primeiro
                # quadro também vai ao OCR, mesmo se o registro precisar repetir.
                if first_frame is not None and time.monotonic()-first_frame[2]>8:
                    # Uma central indisponível não pode prender o último quadro
                    # depois de o produtor encerrar.
                    first_frame=None
                    continue
                if (can_switch or browser) and first_frame is None:
                    try:first_frame=video.get(timeout=.4)
                    except queue.Empty:continue
                    if time.monotonic()-first_frame[2]>8:
                        first_frame=None
                        continue
                remaining=register_at-time.monotonic()
                if remaining>0:
                    stop.wait(min(.25,remaining))
                    continue
                if can_switch and not can_switch():return
                route=' · Chrome' if browser else ' · vídeo anunciado' if media.announced else ''
                video_id=media.id if media is not None and url_do_video(media.id) and not media.local else ''
                registered=notify('youtube','Ao vivo · '+label+' · '+reader+route,
                                  Reader=reader,LiveVideo=video_id) is not None
                if not registered:
                    register_at=time.monotonic()+1
                    continue
                # Se o quadro vencer sem confirmação, a retomada ainda pertence
                # ao vídeo anterior. Até o aviso de reconexão abriria nova sessão.
                if accept_video:accept_video()
                if not enabled:notify('voice',voice_status)
            if first_frame is not None:
                frame,pts,at=first_frame
                first_frame=None
            else:
                if find_replacement:
                    replacement=find_replacement(live_rounds)
                    if replacement:return replacement
                try:frame,pts,at=video.get(timeout=.4)
                except queue.Empty:continue
            if not watching(channel,capture_id):break
            if time.monotonic()-at>8:continue
            if on_first_frame is not None:
                on_first_frame()
                on_first_frame=None
            on_no_frame=None
            heard=[]
            while not words.empty():
                vals,t=words.get()
                if pts-t<12:heard.append((vals,t))
            if generic:
                data=generic_reader.ler(frame,pts)
                for vals,t in heard:
                    data.extend(detector.Deteccao(v,'audio',t,t+3) for v in vals)
                for detection in data:
                    result=confirm.aceitar(detection)
                    if result and placar!=result.valor:
                        placar=result.valor
                        notify('ocr','Placar · '+placar,Last=placar)
                continue
            snapshot=state
            if slot['Day']!=snapshot['day']:break
            rounds=live_targets(slot,snapshot)
            area=snapshot['prefs']['Crop'] if reader==channel else None
            visible={}
            confirmed={}
            pending={(r['Name'],r['Prize']) for q in snapshot.get('pending',()) if (r:=q['Result'])['Day']==slot['Day']}
            recheck={(r['Name'],r['Prize'],r['Number']) for r in snapshot['results']
                     if r['Day']==slot['Day'] and (r['Name'],r['Prize']) in pending}

            def read_position(a,reading):
                rows,msg=reading
                if a['Name'] not in checks:
                    checks[a['Name']]=Verify(a['Name'])
                check=checks[a['Name']]
                check.sent.difference_update((i,n) for name,i,n in recheck if name==a['Name'] and rows.get(i,('',0))[0]==n)
                hits=list(check.video(rows,pts))
                for vals,t in heard:hits.extend(check.speech(vals,t))
                if rows:
                    visible[a['Name']]=msg
                if hits or any((i,n) in check.sent for i,(n,_) in rows.items()):
                    confirmed.setdefault(a['Name'].startswith('LOOK '),a)
                if hits:
                    read_at=time.time_ns()//1_000_000
                    # O primeiro prêmio pode ativar a dupla no mesmo pedido.
                    # Durante a leitura, preserve a coluna já confirmada.
                    current={r['Name'].startswith('LOOK '):r for r in live_rounds}
                    current.update(confirmed)
                    focus=list(current.values())
                    accepted=publish(channel,a,check,hits,capture_id=capture_id,preview_id=preview_id,
                                     live_rounds=focus if preview_id and focus!=live_rounds else None)
                    audit.add(a,accepted)
                    proof.read(a,accepted,reader,read_at=read_at)

            readings=board.read_all(frame,rounds,area,reader,None if strict else slot,
                                    require_date=strict,live=True,on_read=read_position)
            current_rounds=list(confirmed.values())
            message=' • '.join(visible.values()) or (readings[0][1] if readings else 'Aguardando quadro da rodada')
            if preview_id and current_rounds and current_rounds!=live_rounds:
                if notify('ocr',message,LiveRounds=current_rounds) is not None:
                    live_rounds=current_rounds
            else:
                notify('ocr',message)
            summary=audit.summary(state['results'])
            if summary and summary!=audit_text:
                if notify('ocrCheck',summary) is not None:audit_text=summary
        if entrega_restrita is not None:
            raise EntregaVideoRestrita(entrega_restrita)
        if (on_no_frame is not None and finished.is_set()
                and watching(channel,capture_id) and state['prefs']['Voice']==voice):
            on_no_frame()
    finally:
        stop.set()
        active.clear()
        for t in tasks:
            if t.ident is not None:t.join(timeout=2)
        preview=preview_path(capture_id,preview_id)
        for path in (preview,preview.with_suffix('.tmp')):
            try:path.unlink(missing_ok=True)
            except OSError:pass
        capture_status(channel,capture_id,'voice','Em espera' if enabled else 'Desativada',PreviewID=preview_id)
        capture_status(channel,capture_id,'ocr','Em espera',PreviewID=preview_id)

def live(espera_youtube=None):
    if espera_youtube is None:espera_youtube=EsperaYouTube()
    closed_file=config.PASTA.parent/'lives-encerradas.json'
    closed=frozenset()
    try:
        saved_ids=json.loads(closed_file.read_text(encoding='utf-8'))
        if not isinstance(saved_ids,list):raise ValueError('Lista de vídeos esperada')
        closed=frozenset(video for video in saved_ids if isinstance(video,str) and url_do_video(video))
    except FileNotFoundError:
        pass
    except (OSError,ValueError) as exc:
        log.warning('Leitura das lives encerradas · %s',type(exc).__name__)
    retry_at={}
    known_live={}
    checked_announcements={}
    video_restrictions={}
    previous_capture=None
    resume=None
    def probe(c,stop,*,exclude='',unfinished=False,reconnect=None):
        if espera_youtube.pending(c,time.monotonic()):
            return None,None,False
        excluded=closed | {exclude}

        def confirmed_live(snapshot):
            now=time.monotonic()
            current_ids={s.get('Video') for s in (snapshot.get('focus'),snapshot.get('pair'))
                         if s and s.get('Source')=='Canal · '+c}
            cooling={video for (reader,video),due in retry_at.items() if reader==c and due>now}
            return catalog_live_video(c,snapshot,current_ids,excluded | cooling,now)

        route='canal'
        def consult(address,browser_video=None,**options):
            nonlocal route
            route='vídeo' if address.startswith('https://www.youtube.com/watch?') else 'canal'
            try:
                return resolver(address,parada=stop,**options)
            except (VerificacaoYouTubeNecessaria,TempoConsultaYouTube) as exc:
                if stop.is_set() or not browser_playback_enabled(c,state):
                    raise
                if isinstance(exc,TempoConsultaYouTube):
                    catalog_video=confirmed_live(state)
                    same_video=address==url_do_video(catalog_video)
                    channel_search=route=='canal' and reconnect is None
                    # O vídeo já capturado pode continuar ao vivo mesmo que
                    # o catálogo também tenha vencido. O player do Chrome
                    # exige a URL exata e o indicador Ao vivo antes de ler.
                    same_capture=(reconnect is not None and
                                  reconnect[2]==reconnect[0].id and
                                  browser_video==reconnect[0].id and
                                  address==url_do_video(reconnect[0].id))
                    if not (same_video or channel_search or same_capture):
                        raise
                    if not same_capture:browser_video=catalog_video
                elif not browser_video and route=='canal' and reconnect is None:
                    # Uma live pública confirmada pode começar fora da agenda.
                    try:
                        live_ids=catalog_live_ids(catalog(c,parada=stop,max_entries=8))
                    except (OSError,ValueError,SubprocessError):
                        live_ids=()
                    now=time.monotonic()
                    available=[video for video in live_ids if video not in excluded and retry_at.get((c,video),0)<=now]
                    if len(available)==1:
                        browser_video=available[0]
                if (browser_video not in excluded and url_do_video(browser_video) and not stop.is_set()
                        and browser_playback_enabled(c,state)):
                    return Midia(browser_video,(),browser=True)
                raise

        def accepted(media,slot):
            if not stop.is_set():
                espera_youtube.resolved(c)
            return media,slot,False

        def current_slot(media):
            snapshot=state
            announced=browser_slot(c,media.id,snapshot) if media.browser else None
            public_live=(not media.local and c==snapshot['prefs']['Channel']
                         and media.id==confirmed_live(snapshot))
            slot=announced or identify_live(media,snapshot,public_live=public_live)
            if slot and slot.get('OCRHeader') and public_live:
                slot['PublicLive']=True
            return slot

        def usable(media):
            if not media or media.id in excluded or stop.is_set():return None
            if config.MODO_PLACAR:return accepted(media,None)
            if retry_at.get((c,media.id),0)>time.monotonic():return None
            slot=current_slot(media)
            if slot and (not unfinished or (not slot.get('OCRHeader') or slot.get('PublicLive')) and not complete(slot)):
                return accepted(media,slot)

        try:
            if reconnect is not None:
                media,slot,target=reconnect
                video=target or media.id
                if video in excluded:return None,None,False
                browser_video=video if (browser_playback_enabled(c,state) and (
                    (media.browser or bool(slot and not slot.get('OCRHeader'))) and video==media.id
                    or browser_slot(c,video,state)
                    or video==catalog_live_video(c,state,set(),excluded,time.monotonic())
                )) else None
                if target==media.id:
                    refreshed=consult(url_do_video(target),browser_video,confirmar_fim=True)
                else:
                    address=url_do_video(target) if target else 'https://www.youtube.com/'+c+'/live'
                    refreshed=consult(address,browser_video)
                if (stop.is_set() or not refreshed or refreshed.local or not url_do_video(refreshed.id)
                        or refreshed.id in excluded or target and refreshed.id!=target):
                    return None,None,False
                if refreshed.id==media.id:
                    if slot is None and not config.MODO_PLACAR:
                        slot=current_slot(refreshed)
                    if slot is not None or config.MODO_PLACAR:
                        return accepted(replace(refreshed,announced=media.announced),slot)
                elif unfinished:
                    return usable(replace(refreshed,announced=bool(target))) or (None,None,False)
                return None,None,False
            url=url_da_live(config.URL_LIVE) if config.MODO_PLACAR else 'https://www.youtube.com/'+c+'/live'
            snapshot=state
            now=time.monotonic()
            checked=checked_announcements.setdefault(c,{})
            recent={video for video,at in checked.items() if now-at<25}
            current_ids={s.get('Video') for s in (snapshot.get('focus'),snapshot.get('pair'))
                         if s and s.get('Source')=='Canal · '+c}
            announced=None
            active_id=None
            if not config.MODO_PLACAR:
                announced=announced_video(c,snapshot,recent,excluded=excluded,unfinished=unfinished)
                active_id=confirmed_live(snapshot)
            hint=active_id or announced or known_live.get(c)
            direct=url_do_video(hint)
            if hint in excluded or direct==url or retry_at.get((c,hint),0)>now:
                direct=None
            browser_video=hint if (direct and browser_playback_enabled(c,snapshot)
                                  and (hint==active_id or browser_slot(c,hint,snapshot))) else None
            # O catálogo e a agenda ordenam a consulta ao mesmo canal. O vídeo
            # precisa responder como ativo e o OCR continua validando o quadro.
            first=bool(direct and hint not in recent and (hint==active_id or hint in current_ids or hint==known_live.get(c)))
            last_error=None
            channel_media=None
            for address in ([direct,url] if first else [url,direct]):
                if stop.is_set():return None,None,False
                if not address:continue
                if address==direct:
                    if channel_media and channel_media.id==hint:continue
                    checked[hint]=time.monotonic()
                try:
                    media=consult(address,browser_video)
                except ConsultaYouTubeRestrita:
                    raise
                except ErroCaptura as exc:
                    # Um anúncio indisponível não invalida outro vídeo público do canal.
                    if address!=direct and not isinstance(exc,TempoConsultaYouTube):raise
                    last_error=exc
                    continue
                if address==direct:
                    if not media or media.id!=hint:continue
                    media=replace(media,announced=media.id==announced)
                else:
                    channel_media=media
                current=usable(media)
                if current:return current
            if last_error is not None:raise last_error
            return None,None,False
        except TransmissaoEncerrada:
            if reconnect is not None and target==media.id:raise
            return None,None,False
        except Exception as exc:
            if stop.is_set():return None,None,False
            if isinstance(exc,ConsultaYouTubeRestrita):
                espera_youtube.refused(c,exc,time.monotonic())
            log.warning('Consulta %s · %s · %s',c,route,str(exc) if isinstance(exc,ErroCaptura) else type(exc).__name__)
            return None,None,True
    with ThreadPoolExecutor(max_workers=3) as pool:
        while True:
            snapshot=state
            channel=snapshot['prefs']['Channel']
            capture_id=snapshot.get('captureID','')
            day=snapshot['day']
            def current_capture():return watching(channel,capture_id) and state['day']==day
            if not current_capture():
                previous_capture=None
                resume=None
                time.sleep(.25)
                continue
            capture_status(channel,capture_id,'readerPulse','')
            capture=(channel,capture_id,day)
            if previous_capture!=capture:
                retry_at.clear()
                known_live.clear()
                checked_announcements.clear()
                video_restrictions.clear()
                previous_capture=capture
                attempts=0
                saved=snapshot.get('resumeLive') or (not config.MODO_PLACAR and snapshot.get('completedLive')) or {}
                reader,video_id=saved.get('Reader'),saved.get('Video')
                resume=(reader,Midia(video_id,()),None) if (
                    saved.get('Day')==day and reader in CHANNELS and url_do_video(video_id) and video_id not in closed
                ) else None
            started=time.monotonic()
            retry_after=None
            retry_at={key:due for key,due in retry_at.items() if due>started}
            try:
                stop=threading.Event()
                recovering=resume is not None
                if recovering:
                    reader,media,slot=resume
                    candidates=[reader]
                    can_advance=recovery_complete(reader,media,snapshot)
                    target=media.id
                    if can_advance:
                        checked=checked_announcements.setdefault(reader,{})
                        current_ids={item['Video'] for item in (snapshot.get('focus'),snapshot.get('pair'))
                                     if item and item['Day']==day and item.get('Source')=='Canal · '+reader
                                     and url_do_video(item.get('Video')) and not complete(item)}
                        excluded=closed | {media.id}
                        recent={video for video,at in checked.items() if started-at<25}
                        cooling={video for source,video in retry_at if source==reader}
                        latest=catalog_live_video(reader,snapshot,current_ids,excluded | recent | cooling,started)
                        if latest in current_ids:
                            target=latest
                            checked[target]=started
                    # Sem nova live confirmada, alternar as rotas de retomada.
                    if target==media.id and attempts>=2 and not config.MODO_PLACAR:
                        routes=[None,media.id]
                        if can_advance:
                            hint=announced_video(reader,snapshot,checked,excluded=excluded,unfinished=True)
                            if hint:routes.insert(1,hint)
                        target=routes[(attempts-2)%len(routes)]
                        if target and target!=media.id:
                            if target in checked:checked.clear()
                            checked[target]=started
                    attempts+=1
                    def lookup(video):
                        return pool.submit(probe,reader,stop,reconnect=(media,slot,video),
                                           unfinished=can_advance)
                    jobs={target:lookup(target)}
                else:
                    candidates=[channel] if config.MODO_PLACAR else live_order(channel,snapshot)
                    jobs={c:pool.submit(probe,c,stop) for c in candidates}
                try:
                    # Não esperar todo o prazo do watch se /live já puder
                    # renovar o sinal. As duas consultas usam a mesma parada.
                    if recovering and target==media.id and not config.MODO_PLACAR:
                        deadline=time.monotonic()+4
                        while not jobs[target].done() and current_capture():
                            if time.monotonic()>=deadline:
                                jobs[None]=lookup(None)
                                attempts=max(attempts,3)  # /live já entrou nesta tentativa
                                break
                            wait([jobs[target]],timeout=.2)
                    current,errors=select_live(jobs,current_capture)
                except TransmissaoEncerrada:
                    if media.id not in closed:
                        closed=closed | {media.id}
                        try:
                            write_atomic(closed_file,json.dumps(sorted(closed)).encode('utf-8'))
                        except OSError as exc:
                            log.warning('Registro das lives encerradas · %s',type(exc).__name__)
                    if not current_capture():continue
                    known_live.pop(reader,None)
                    resume=None
                    current,errors=None,0
                    capture_status(channel,capture_id,'youtube','Live encerrada · buscando nova rodada',
                                   ReleaseLive=True)
                finally:
                    stop.set()
                    for job in jobs.values():job.cancel()
                if not current_capture():continue
                if current and recovering:
                    # A dupla ou o resultado podem ter mudado durante o yt-dlp.
                    source,item,_=current
                    if source.id!=media.id and (not recovery_complete(reader,media,state) or complete(item)):
                        current=None
                    else:
                        current=source,item,reader
                if not current:
                    now=time.monotonic()
                    waits=[blocked for c in candidates if (blocked:=espera_youtube.pending(c,now))]
                    label=''
                    if waits:
                        label='Consulta ao YouTube restrita'
                        if len(waits)!=len(candidates):label+=' em alguns canais'
                        if any(wait.verification for wait in waits):label+=' · verificação de acesso'
                        if len(waits)==len(candidates):
                            retry_after=min(wait.until for wait in waits)
                            label+=f' · próxima tentativa em {ceil(retry_after-now)} s'
                        else:
                            label+=' · nova tentativa automática'
                    if resume:
                        reader,media,_=resume
                        capture_status(channel,capture_id,'youtube',label or 'Reconectando ao mesmo vídeo',
                                       Reader=reader,LiveVideo=media.id)
                    else:
                        label=label or ('Falha na consulta ao YouTube · nova tentativa' if errors else 'Aguardando live da rodada')
                        capture_status(channel,capture_id,'youtube',label,ReleaseLive=True)
                playing=bool(current)
                while current and current_capture():
                    media,slot,reader=current
                    candidate=resume is not None and media.id!=resume[1].id
                    def can_switch():
                        return (current_capture() and not complete(slot)
                                and (not recovering or recovery_complete(reader,resume[1],state)))
                    def accept_video():
                        nonlocal candidate,attempts
                        candidate=False
                        attempts=0
                        known_live[reader]=media.id
                    if not candidate:
                        if not resume:attempts=0
                        known_live[reader]=media.id
                    preview_id=uuid4().hex
                    capture_started=time.monotonic()
                    again=capture_started+config.INTERVALO_LIVE
                    searches={}
                    search_stop=threading.Event()
                    finished=False
                    def find_replacement(confirmed=()):
                        nonlocal again,attempts,finished
                        if not current_capture():return
                        if confirmed:attempts=0
                        today=state['day']
                        federal=(slot['Name']!='FEDERAL' and
                                 any(a['Day']==today and a['Name']=='FEDERAL' for a in state['slots']) and
                                 not complete(dict(Day=today,Name='FEDERAL')))
                        finished=live_complete(confirmed)
                        if recovering:
                            if confirmed and not finished:return
                            finished=recovery_complete(reader,media,state)
                            if not finished:return
                        if not federal and not finished and reader==channel:return
                        if not searches and time.monotonic()>=again:
                            again=time.monotonic()+config.INTERVALO_LIVE
                            if recovering:candidates=[reader]
                            else:candidates=live_order(channel,state) if federal or finished else [channel]
                            searches.update({c:pool.submit(probe,c,search_stop,exclude=media.id,unfinished=finished)
                                             for c in candidates})
                        for c,job in list(searches.items()):
                            if not job.done():continue
                            del searches[c]
                            source,item,_=job.result()
                            if not source or not item:continue
                            if item.get('OCRHeader') and not (finished and item.get('PublicLive')):continue
                            if recovering:
                                if not source.local and url_do_video(source.id) and not complete(item):return source,item,c
                                continue
                            if federal and item['Name']=='FEDERAL':return source,item,c
                            if finished and not complete(item):return source,item,c
                            if (c==channel and reader!=channel
                                and (item['Day'],item['Name'])==(slot['Day'],slot['Name'])):
                                return source,item,c
                    try:
                        options={'can_switch':can_switch,'accept_video':accept_video} if candidate else {}
                        video_key=(reader,media.id)
                        if video_key in video_restrictions:
                            options['on_first_frame']=lambda:video_restrictions.pop(video_key,None)
                        if recovering and not config.MODO_PLACAR and target==media.id and attempts==1:
                            # A consulta direta respondeu, mas sem quadro vale
                            # tentar /live antes de abrir outro endereço do watch.
                            def try_channel_next():
                                nonlocal attempts
                                attempts=2
                            options['on_no_frame']=try_channel_next
                        current=monitor(media,channel,slot,reader,
                            find_replacement if slot else None,capture_id=capture_id,preview_id=preview_id,**options)
                    except EntregaVideoRestrita as exc:
                        if not current_capture():break
                        log.warning('Captura %s · %s',reader,exc)
                        index=video_restrictions.get(video_key,0)
                        delay=INTERVALOS_RESTRICAO_YOUTUBE[index]
                        video_restrictions[video_key]=min(index+1,len(INTERVALOS_RESTRICAO_YOUTUBE)-1)
                        retry_after=time.monotonic()+delay
                        if media.browser and resume is None:
                            retry_at[video_key]=retry_after
                            known_live.pop(reader,None)
                            capture_status(channel,capture_id,'youtube',
                                           f'Aguardando a live no Chrome · próxima tentativa em {delay} s',
                                           ReleaseLive=True)
                            playing=False
                            break
                        if not candidate:
                            resume=(reader,media,slot)
                        resume_reader,resume_media,_=resume
                        reason='Aguardando a live no Chrome' if media.browser else 'Entrega de vídeo recusada'
                        capture_status(channel,capture_id,'youtube',
                                       f'{reason} · próxima tentativa em {delay} s',
                                       Reader=resume_reader,LiveVideo=resume_media.id)
                        break
                    except Exception as exc:
                        log.warning('Leitor interrompido · %s',type(exc).__name__)
                        current=None
                    finally:
                        search_stop.set()
                        for pending in searches.values():pending.cancel()
                    ended=time.monotonic()
                    if candidate:
                        # Sem quadro, manter a dupla concluída e o rodízio de rotas.
                        break
                    if current and (not recovering or recovery_complete(reader,media,state) and not complete(current[1])):
                        resume=(reader,media,slot) if finished else None
                        continue
                    # Os prêmios completos encerram a apuração. A transmissão
                    # pode seguir no ar; uma falha da captura ainda pede o mesmo vídeo.
                    if current_capture() and not media.local and url_do_video(media.id):
                        resume=(reader,media,slot)
                        capture_status(channel,capture_id,'youtube','Reconectando ao mesmo vídeo',
                                       Reader=reader,PreviewID=preview_id,LiveVideo=media.id)
                    else:
                        resume=None
                        if ended-capture_started<5:
                            retry_at[(reader,media.id)]=time.monotonic()+30
                    break
                if playing and not resume and current_capture():
                    capture_status(channel,capture_id,'youtube','Buscando sinal da live novamente',ReleaseLive=True)
            except Exception as ex:
                log.warning('Live %s',type(ex).__name__)
                if not current_capture():continue
                if resume:
                    reader,media,_=resume
                    capture_status(channel,capture_id,'youtube','Reconectando ao mesmo vídeo',
                                   Reader=reader,LiveVideo=media.id)
                else:
                    capture_status(channel,capture_id,'youtube','Falha na captura · nova tentativa')
            interval=min(config.INTERVALO_LIVE,5) if resume else config.INTERVALO_LIVE
            end=retry_after if retry_after is not None else max(time.monotonic()+1,started+interval)
            while current_capture() and time.monotonic()<end:time.sleep(.25)


def control_obs(obs):
    global state
    delay=1
    last_status=None
    last_program=None
    last_proof=None
    progress=heartbeat(status,'obsPulse',10)
    while True:
        try:
            snapshot=send()
            if snapshot is None:raise OSError("Estado da central indisponível")
            state=snapshot
            if config.MODO_PLACAR:
                snapshot['text']=placar
                snapshot['prefs'].update(Port=config.OBS_PORTA,Source=config.OBS_FONTE,Switch=False)
                snapshot['password']=config.OBS_SENHA or snapshot['password']
            obs_status=obs.sync(snapshot)
            message=obs_status+(' · '+obs.receipt if obs.receipt else '')
            if message!=last_status and status('obs',message) is not None:
                last_status=message
            program=obs.program if obs.program in SCENES.values() else ('Cena externa' if obs.program else 'Sem confirmação')
            if program!=last_program and status('program',program) is not None:
                last_program=program
            if not config.MODO_PLACAR and snapshot.get('proofEnabled'):
                try:
                    proof.observe(snapshot,obs.program==SCENES['resultados'] and obs_status=='Conectado',
                                  snapshot['password'] or config.OBS_SENHA)
                    if proof.notice!=last_proof and status('proof',proof.notice) is not None:
                        last_proof=proof.notice
                except Exception as exc:
                    log.warning('Conferência do Programa %s',type(exc).__name__)
        except Exception as ex:
            log.warning("Central %s · nova tentativa em %s s",type(ex).__name__,delay)
            time.sleep(delay)
            delay=min(8,delay*2)
            continue
        finally:
            progress()
        delay=1
        changed.wait(.5 if obs.client is not None else 3)
        changed.clear()


def run():
    global state,board
    state=send()
    espera_youtube=EsperaYouTube()
    obs=StudioOBS(url)
    threading.Thread(target=control_obs,args=(obs,),daemon=True).start()
    if not config.MODO_PLACAR:
        import look,rio
        for k,module in [('look',look),('rio',rio)]:
            threading.Thread(target=portal_monitor,args=(k,module),daemon=True).start()
    try:preparar_voz()
    except Exception as ex:log.warning('Inicialização da voz %s',type(ex).__name__)
    if not config.MODO_PLACAR:
        status('ocr','Carregando modelo')
        board=Board()
        status('ocrReserve','Tesseract disponível' if board.tesseract else 'Tesseract indisponível')
    report('engine','Pronto')
    report('ocr','Em espera')
    report('voice','Em espera' if state['prefs']['Voice'] else 'Desativada')
    if not config.MODO_PLACAR:
        # Primeiro o modelo. Não iniciar duas consultas yt-dlp e o histórico
        # durante o carregamento das DLLs e dos pesos do OCR no Windows.
        import history,archive_look
        threading.Thread(target=refresh,daemon=True).start()
        threading.Thread(target=recover,args=(espera_youtube,),daemon=True).start()
        threading.Thread(target=history.monitor,args=(lambda:state,report),daemon=True).start()
        threading.Thread(target=archive_look.monitor,args=(lambda:state,send),daemon=True).start()
        for region in history.PUBLIC:
            threading.Thread(target=history.monitor_ranking,args=(lambda:state,report,region),daemon=True).start()
    live(espera_youtube)

if __name__=='__main__':
    whisper=None
    if sys.argv[1]=='--preparar-modelos':
        preparar_voz()
        Board()
        try:voice()
        except Exception as exc:log.warning("Voz pendente %s",type(exc).__name__)
    else:
        url=sys.argv[1]
        token=sys.stdin.readline().strip()
        run()
