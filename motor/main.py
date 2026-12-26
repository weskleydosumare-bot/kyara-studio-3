"""Serviço local de captura, conferência e integração da Kyara Studio."""
import json,logging,os,sys,threading,time,re,queue
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
import config
from channel import catalog,merge_catalogs,parse,live_slot,archived_frame,CHANNELS
from stream_capture import resolver,capturar
from obs_updater import StudioOBS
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

def send(**data):
    req=Request(url+'/api/worker',json.dumps(data,ensure_ascii=False).encode(),
                {'Content-Type':'application/json','X-Kyara':token})
    try:
        with http.open(req,timeout=3) as response:info=json.load(response)
        if data.get('Result') or data.get('Last'):changed.set()
        return info
    except HTTPError as e:
        if e.code==403:os._exit(1)
        if e.code==409:return None
        raise

def report(key,value,**data):
    return send(Key=key,Value=value,**data)

def watching(channel):
    p=state['prefs']
    return p['Running'] and p['Channel']==channel

def ordered(preferred):
    return [preferred]+[ch for ch in CHANNELS if ch!=preferred]

def complete(slot):
    return len({r['Prize'] for r in state['results'] if r['Name']==slot['Name'] and r['Day']==slot['Day']})==7

def refresh():
    from concurrent.futures import ThreadPoolExecutor,as_completed
    due=0
    previous=None
    while True:
        channel=state['prefs']['Channel']
        key=channel,state['day']
        if not watching(channel) or (previous==key and time.time()<due):
            time.sleep(1)
            continue
        previous=key
        catalogs={}
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures={pool.submit(catalog,c):c for c in ordered(channel)}
            for job in as_completed(futures):
                c=futures[job]
                try:
                    entries=job.result()
                    slots=[parse(e.get('title'),e.get('id')) for e in entries]
                    daily=sum(1 for a in slots if a and a['Day']==key[1])
                    catalogs[c]=entries
                    status=f'{daily} anúncios hoje'
                except Exception as exc:
                    log.warning('Agenda %s %s',c,type(exc).__name__)
                    status='Sem resposta'
                if not watching(channel):break
                report('channel'+str(CHANNELS.index(c)),status,Channel=channel)
        if not watching(channel):continue
        result=merge_catalogs({c:catalogs[c] for c in ordered(channel) if c in catalogs},key[1])
        response=report('agenda',f'{len(catalogs)}/{len(CHANNELS)} canais consultados',Schedule=result,Channel=channel)
        if response:
            for slot in response['slots']:
                if (slot['Day']==key[1] and slot['Video'] and not complete(slot)
                    and slot_time(slot)<time.time()-1200 and not historical.full()):
                    historical.put((channel,slot))
        due=time.time()+(300 if len(catalogs)==len(CHANNELS) else 60)

def store(channel,slot,prize,number,origin,msg):
    if not watching(channel):return
    send(Channel=channel,Result={**slot,'Prize':prize,'Number':number,'Origin':origin})

def targets(slot,reader):
    from board import PAIRED
    if slot['Day']!=state['day']:return []
    daily={s['Name']:s for s in state['slots'] if s['Day']==slot['Day']}
    primary=daily.get(slot['Name'],slot)
    result=[primary]
    if (CHANNELS.index(reader) in PAIRED or reader==CHANNELS[2]) and not slot['Name'].startswith('LOOK'):
        pair=daily.get('LOOK '+primary['Time'][:2])
        if pair and abs(slot_time(primary)-slot_time(pair))<=600:result.append(pair)
    return result

def recover():
    finished=set()
    while True:
        channel,item=historical.get()
        reader=item['Source'].split(' · ')[-1]
        if reader not in CHANNELS or item['Video'] in finished or not watching(channel) or complete(item):continue
        while active.is_set():time.sleep(2)
        try:
            check=Verify()
            for frame in archived_frame(item['Video'],(.96,.94,.92,.89)):
                if not watching(channel) or active.is_set() or complete(item):break
                area=state['prefs']['Crop'] if reader==channel else None
                rows,msg=board.read(frame,item,area,reader,item)
                for i,n,_ in check.video(rows,0):
                    store(channel,item,i,n,'Arquivo do canal',msg)
                if len(check.sent)>=7:break
            total=len(check.sent)
            if total>=7:finished.add(item['Video'])
            report('archive',f"{item['Name']} · {total} posições lidas")
        except Exception as ex:
            report('archive','Gravação indisponível')
            log.warning("Arquivo %s",type(ex).__name__)

def portal_monitor(key,portal):
    from look import get_one
    names={'PPT','PTM','PT','PTV','PTN','COR'}
    while True:
        delay=3
        try:
            snapshot=state
            channel=snapshot['prefs']['Channel']
            if not watching(channel):
                report(key,'Pausado')
            else:
                slots={s['Name']:s for s in snapshot['slots'] if s['Day']==snapshot['day'] and
                       (s['Name'].startswith('LOOK ') if key=='look' else s['Name'] in names)}
                saved={(r['Name'],r['Prize']) for r in snapshot['results']}
                due={n:s for n,s in slots.items() if slot_time(s)<=time.time()}
                missing={(n,i) for n in due for i in range(1,8)}-saved
                if missing:
                    # A primeira página válida já pode publicar. Consultar as demais só para lacunas.
                    for source in ('Certo','Fácil','Loterias'):
                        if not missing or not watching(channel):break
                        try:
                            body=get_one(source,portal.SOURCES[source])
                            if not body:continue
                            rounds=portal.parse_page(source,body,snapshot['day'])
                        except Exception as ex:
                            log.warning('%s %s %s',key,source,type(ex).__name__)
                            continue
                        for name,prizes in rounds.items():
                            for i,number in sorted(prizes.items()):
                                if (name,i) not in missing:continue
                                response=send(Channel=channel,Result={**due[name],'Prize':i,'Number':number,
                                    'Origin':('Rio' if key=='rio' else 'LOOK')+' · '+source})
                                if response:missing.discard((name,i))
                count=7*len(due)
                report(key,f'{count-len(missing)}/{count} prêmios'+(' · em busca' if missing else '') if count else 'Aguardando rodada')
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

def speak(inp,out,stop):
    global whisper
    try:
        if whisper is None:whisper=voice()
        report('voice','Ouvindo · 3 s')
        while not stop.is_set():
            try:block,pts=inp.get(timeout=.4)
            except queue.Empty:continue
            if not state['prefs']['Voice']:continue
            seg,_=whisper.transcribe(block,language='pt',beam_size=2,vad_filter=True,condition_on_previous_text=False)
            text=normalizar(' '.join(x.text for x in seg))
            if config.MODO_PLACAR:
                from detector import resultados
                out.put((set(resultados(text,re.compile(config.PADRAO,re.I),falado=True)),pts))
                continue
            text=EXTENSO.sub(lambda m:NUMEROS_PT[m.group()],text)
            text=re.sub(r'(?<=\d)[.,](?=\d{3}\b)','',text)
            values=set(re.findall(r'\b[0-9]{3,5}\b',text))
            for seq in re.findall(r'\b\d{1,2}(?:[\s,]+\d{1,2}){1,3}\b',text):
                values.add(re.sub('[^0-9]','',seq))
            out.put((values,pts))
    except Exception as e:
        log.warning("Voz %s",type(e).__name__)
        report('voice','Falha · OCR continua')

def feed(media,video,audio,stop):
    import av,numpy as np
    buf=np.empty(0,dtype=np.int16)
    start=None
    try:
        for f in capturar(media,stop):
            if isinstance(f,av.VideoFrame):
                if video.full():
                    try:video.get_nowait()
                    except queue.Empty:pass
                video.put((f.to_ndarray(format='bgr24'),f.time,time.monotonic()))
            else:
                if start is None or abs(start+len(buf)/16000-f.time)>.2:
                    start=f.time
                    buf=np.empty(0,dtype=np.int16)
                buf=np.concatenate((buf,f.to_ndarray().ravel()))
                while len(buf)>=48000:
                    if not audio.full():audio.put((buf[:48000].astype(np.float32)/32768,start))
                    start+=3
                    buf=buf[48000:]
    except Exception as ex:
        log.warning("Fim da captura %s",type(ex).__name__)
        if not stop.is_set():
            report('youtube','Falha de captura · nova tentativa')
    finally:stop.set()

def slot_time(slot):
    from datetime import datetime
    return datetime.fromisoformat(slot['Day']+'T'+slot['Time']+':00-03:00').timestamp()

def federal_due(now):
    snapshot=state
    return any(s['Day']==snapshot['day'] and s['Name']=='FEDERAL'
               and -600<=now-slot_time(s)<1800 and not complete(s)
               for s in snapshot['slots'])

def select_live(jobs,prefer_federal):
    # Mantém outra live útil como reserva. Nunca exige concordância entre canais.
    fallback=None
    errors=0
    for reader,job in jobs.items():
        media,slot,error=job.result()
        errors+=int(error)
        if not media:continue
        if prefer_federal and slot['Name']!='FEDERAL':
            if not fallback:fallback=(media,slot,reader)
            continue
        return (media,slot,reader),errors
    return fallback,errors

def monitor(media,channel,slot,reader,find_federal=None):
    import cv2
    import detector
    global placar
    stop=threading.Event()
    video,audio,words=queue.Queue(1),queue.Queue(2),queue.Queue()
    generic=config.MODO_PLACAR
    if generic:
        confirm=detector.Confirmador()
        generic_reader=detector.LeitorOCR(re.compile(config.PADRAO,re.I),detector.carregar_area())
    checks={}
    audit=OcrAudit()
    audit_text=''
    active.set()
    enabled=state['prefs']['Voice']
    try:
        tasks=[threading.Thread(target=feed,args=(media,video,audio,stop),daemon=True)]
        if enabled:tasks.append(threading.Thread(target=speak,args=(audio,words,stop),daemon=True))
        else:report('voice','Desativada')
        for t in tasks:t.start()
        while watching(channel) and not stop.is_set() and state['prefs']['Voice']==enabled:
            if find_federal:
                replacement=find_federal()
                if replacement:return replacement
            try:frame,pts,at=video.get(timeout=.4)
            except queue.Empty:continue
            if time.monotonic()-at>8:continue
            try:
                cv2.imencode('.jpg',frame)[1].tofile('frame.tmp')
                os.replace('frame.tmp','frame.jpg')
            except OSError:pass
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
                        report('ocr','Placar · '+placar,Last=placar)
                continue
            if slot['Day']!=state['day'] or time.time()>slot_time(slot)+5100:break
            if any(a['Day']==slot['Day'] and not a['Name'].startswith('LOOK ') and
                slot_time(slot)+1200<slot_time(a)<=time.time()+600 for a in state['slots']):break
            messages=[]
            rounds=targets(slot,reader)
            area=state['prefs']['Crop'] if reader==channel else None
            readings=board.read_all(frame,rounds,area,reader,slot)
            for a,(rows,msg) in zip(rounds,readings):
                check=checks.setdefault(a['Name'],Verify())
                messages.append(msg)
                if time.time()<slot_time(a):continue
                if not rows:
                    check.waiting.clear()
                    continue
                hits=list(check.video(rows,pts))
                for vals,t in heard:hits.extend(check.speech(vals,t))
                for i,n,origin in hits:
                    if not any(r['Day']==a['Day'] and r['Name']==a['Name'] and
                               r['Prize']==i and r['Number']==n for r in state['results']):
                        store(channel,a,i,n,origin,msg)
                audit.add(a,hits)
            summary=audit.summary(state['results'])
            if summary and summary!=audit_text:
                report('ocrCheck',summary)
                audit_text=summary
            report('ocr',' • '.join(messages))
    finally:
        stop.set()
        active.clear()
        for t in tasks:t.join(timeout=2)
        report('voice','Em espera' if enabled else 'Desativada')
        report('ocr','Em espera')

def live():
    from stream_capture import url_da_live
    from concurrent.futures import ThreadPoolExecutor
    def probe(c):
        url=url_da_live(config.URL_LIVE) if config.MODO_PLACAR else 'https://www.youtube.com/'+c+'/live'
        try:
            media=resolver(url)
            if not media:return None,None,False
            if config.MODO_PLACAR:return media,None,False
            slot=live_slot(media.title,media.id,state['slots'],state['day'])
            if slot and slot['Day']==state['day'] and -3600<=time.time()-slot_time(slot)<5100:
                if not any(a['Day']==slot['Day'] and not a['Name'].startswith('LOOK ') and
                    slot_time(slot)+1200<slot_time(a)<=time.time()+600 for a in state['slots']):
                    return media,slot,False
            return None,None,False
        except Exception as exc:
            log.warning('Consulta %s %s',c,type(exc).__name__)
            return None,None,True
    with ThreadPoolExecutor(max_workers=3) as pool:
        while True:
            channel=state['prefs']['Channel']
            if not watching(channel):time.sleep(.8);continue
            started=time.monotonic()
            candidates=[channel] if config.MODO_PLACAR else ordered(channel)
            errors=0
            try:
                priority=not config.MODO_PLACAR and federal_due(time.time())
                if priority:candidates=ordered(CHANNELS[4])
                jobs={c:pool.submit(probe,c) for c in candidates}
                current,errors=select_live(jobs,priority)
                for pending in jobs.values():pending.cancel()
                if not current:
                    report('youtube','Falha na consulta' if errors==len(candidates) else 'Aguardando live da rodada')
                # Enquanto a LOOK está no ar, procurar a Federal sem parar o áudio nem o OCR.
                again=time.monotonic()+config.INTERVALO_LIVE if priority else 0
                searches={}
                def find_federal():
                    nonlocal again
                    if not federal_due(time.time()):return
                    if not searches and time.monotonic()>=again:
                        again=time.monotonic()+config.INTERVALO_LIVE
                        searches.update({c:pool.submit(probe,c) for c in ordered(CHANNELS[4])})
                    for c,job in list(searches.items()):
                        if not job.done():continue
                        del searches[c]
                        source,item,_=job.result()
                        if source and item['Name']=='FEDERAL':return source,item,c
                try:
                    while current and watching(channel):
                        media,slot,reader=current
                        label='Placar' if config.MODO_PLACAR else slot['Name']
                        report('youtube','Ao vivo · '+label+' · '+reader,Channel=channel)
                        current=monitor(media,channel,slot,reader,
                            find_federal if slot and label!='FEDERAL' else None)
                finally:
                    for pending in searches.values():pending.cancel()
            except Exception as ex:
                log.warning('Live %s',type(ex).__name__)
                report('youtube','Falha na captura · nova tentativa')
            end=max(time.monotonic()+1,started+config.INTERVALO_LIVE)
            while watching(channel) and time.monotonic()<end:time.sleep(.25)


def run():
    global state,board
    state=send()
    obs=StudioOBS(url)
    def control():
        global state
        fails=0
        while True:
            try:
                state=send()
                if config.MODO_PLACAR:
                    state['text']=placar
                    state['prefs'].update(Port=config.OBS_PORTA,Source=config.OBS_FONTE,Switch=False)
                    state['password']=config.OBS_SENHA or state['password']
                status=obs.sync(state)
                report('obs',status+(' · '+obs.receipt if obs.receipt else ''))
                fails=0
            except Exception as ex:
                log.warning("Central %s",type(ex).__name__)
                fails+=1
                if fails>=4:os._exit(1)
            changed.wait(.5 if status_ok(obs) else 3)
            changed.clear()
    threading.Thread(target=control,daemon=True).start()
    if not config.MODO_PLACAR:
        import look,rio,history
        threading.Thread(target=history.monitor,args=(lambda:state,report),daemon=True).start()
        for region in history.PUBLIC:
            threading.Thread(target=history.monitor_ranking,args=(lambda:state,report,region),daemon=True).start()
        threading.Thread(target=refresh,daemon=True).start()
        for k,module in [('look',look),('rio',rio)]:
            threading.Thread(target=portal_monitor,args=(k,module),daemon=True).start()
    try:preparar_voz()
    except Exception as ex:log.warning('Inicialização da voz %s',type(ex).__name__)
    if not config.MODO_PLACAR:board=Board()
    report('engine','Pronto')
    report('ocr','Em espera')
    report('voice','Em espera' if state['prefs']['Voice'] else 'Desativada')
    if not config.MODO_PLACAR:threading.Thread(target=recover,daemon=True).start()
    live()

def status_ok(obs):
    return obs.client is not None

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
