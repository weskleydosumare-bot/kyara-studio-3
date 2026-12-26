"""Serviço local de captura, conferência e integração da Kyara Studio."""
import json,logging,os,sys,threading,time,re,queue
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
import config
from channel import catalog,merge_catalogs,parse,live_slot,archived_frame,CHANNELS,DATE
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

def status(key,value,**data):
    try:
        return report(key,value,**data)
    except OSError as exc:
        log.warning('Estado %s %s',key,type(exc).__name__)

def watching(channel,selection=None):
    snapshot=state
    p=snapshot['prefs']
    return p['Running'] and p['Channel']==channel and (selection is None or selection==snapshot.get('selection',0))

def scoped(channel,selection):
    return {'Channel':channel,'Selection':selection}

def ordered(preferred,federal=False):
    first=list(dict.fromkeys((preferred,CHANNELS[4]) if federal else (preferred,)))
    return first+[ch for ch in CHANNELS if ch not in first]

def complete(slot):
    return len({r['Prize'] for r in state['results'] if r['Name']==slot['Name'] and r['Day']==slot['Day']})==7

def ocr_complete(slot):
    return len({r['Prize'] for r in state['results'] if r['Name']==slot['Name']
                and r['Day']==slot['Day'] and r.get('Origin','').startswith(('OCR','Arquivo do canal'))})==7

def refresh_catalogs(channel,today,selection):
    from concurrent.futures import ThreadPoolExecutor,as_completed
    catalogs={}
    def cancelled():return not watching(channel,selection) or state['day']!=today
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures={pool.submit(catalog,c,cancelled):c for c in ordered(channel)}
        for job in as_completed(futures):
            c=futures[job]
            try:
                entries=job.result()
                slots=[parse(e.get('title'),e.get('id')) for e in entries]
                daily=sum(1 for a in slots if a and a['Day']==today)
                catalogs[c]=entries
                label=f'{daily} anúncios hoje'
            except Exception as exc:
                log.warning('Agenda %s %s',c,type(exc).__name__)
                label='Sem resposta'
            if cancelled():return 0
            status('channel'+str(CHANNELS.index(c)),label,**scoped(channel,selection))
    if cancelled():return 0
    result=merge_catalogs({c:catalogs[c] for c in ordered(channel) if c in catalogs},today)
    response=status('agenda',f'{len(catalogs)}/{len(CHANNELS)} canais consultados',Schedule=result,**scoped(channel,selection))
    if not response:return 15
    for slot in sorted(response['slots'],key=complete):
        if (slot['Day']==today and slot['Video'] and not ocr_complete(slot)
            and slot_time(slot)<time.time()-1200 and not historical.full()):
            historical.put_nowait((channel,slot))
    return 300 if len(catalogs)==len(CHANNELS) else 60

def refresh():
    due=0
    previous=None
    while True:
        snapshot=state
        channel=snapshot['prefs']['Channel']
        key=channel,snapshot['day'],snapshot.get('selection',0)
        if not watching(channel,key[2]) or (previous==key and time.time()<due):
            time.sleep(1)
            continue
        previous=key
        try:wait=refresh_catalogs(*key)
        except (OSError,ValueError,KeyError) as exc:
            log.warning('Agenda: %s',type(exc).__name__)
            wait=15
        due=time.time()+wait

def store(channel,slot,prize,number,origin,selection=None):
    if not watching(channel,selection) or slot['Day']!=state['day']:return
    return send(**scoped(channel,selection),Result={**slot,'Prize':prize,'Number':number,'Origin':origin})

def publish(channel,slot,check,hits,archive=False,selection=None):
    accepted=[]
    for prize,number,origin in hits:
        if any(r['Day']==slot['Day'] and r['Name']==slot['Name'] and r['Prize']==prize and r['Number']==number
               for r in state['results']):
            accepted.append((prize,number,origin))
            continue
        for delay in (0,.25,.75):
            if delay:time.sleep(delay)
            try:
                args=(channel,slot,prize,number,'Arquivo do canal' if archive else origin)
                response=store(*args) if selection is None else store(*args,selection)
            except OSError as exc:
                log.warning('Publicação OCR %s %s',slot['Name'],type(exc).__name__)
                continue
            if response is not None:
                accepted.append((prize,number,origin))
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
    if (CHANNELS.index(reader) in PAIRED or reader==CHANNELS[2]) and not slot['Name'].startswith('LOOK'):
        pair=daily.get('LOOK '+primary['Time'][:2])
        if pair and abs(slot_time(primary)-slot_time(pair))<=600:result.append(pair)
    return result

def recover_recording(channel,item,reader,frames):
    rounds=targets(item,reader)
    checks={slot['Name']:Verify() for slot in rounds}
    audit=OcrAudit()
    for index,frame in enumerate(frames):
        if not watching(channel) or item['Day']!=state['day'] or active.is_set():break
        area=state['prefs']['Crop'] if reader==channel else None
        readings=board.read_all(frame,rounds,area,reader,item)
        for slot,(rows,_) in zip(rounds,readings):
            if slot_time(slot)>time.time():continue
            check=checks[slot['Name']]
            hits=list(check.video(rows,index))
            audit.add(slot,publish(channel,slot,check,hits,archive=True))
        if checks and all(len({prize for prize,_ in check.sent})==7 for check in checks.values()):
            break
    summary=audit.summary(state['results'])
    if summary:status('ocrCheck',summary)
    return {name:len({prize for prize,_ in check.sent}) for name,check in checks.items()}

def recover():
    finished=set()
    last_day=None
    while True:
        channel,item=historical.get()
        if item['Day']!=state['day']:continue
        if item['Day']!=last_day:
            finished.clear()
            last_day=item['Day']
        reader=item['Source'].split(' · ')[-1]
        key=item['Video'],item['Name']
        if reader not in CHANNELS or key in finished or not watching(channel) or ocr_complete(item):continue
        while active.is_set() and watching(channel) and item['Day']==state['day']:time.sleep(2)
        if not watching(channel) or item['Day']!=state['day']:continue
        try:
            frames=archived_frame(item['Video'],(.96,.94,.92,.89,.84,.78,.70,.60))
            counts=recover_recording(channel,item,reader,frames)
            if counts.get(item['Name'])==7:finished.add(key)
            label=' • '.join(f'{name} · {n}/7' for name,n in counts.items())
            status('archive',label or 'Aguardando gravação')
        except Exception as ex:
            status('archive','Gravação indisponível · nova tentativa')
            log.warning("Arquivo %s",type(ex).__name__)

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
            if last_day!=snapshot['day']:
                last_day=snapshot['day']
                reviewed.clear()
            if not watching(channel):
                report(key,'Pausado')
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
                if missing or to_review:
                    # A primeira página válida preenche lacunas ou confere o OCR da mesma posição.
                    for source in ('Certo','Fácil','Loterias'):
                        if not (missing or to_review) or not watching(channel):break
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
                                if position in to_review and number==saved[position]['Number']:
                                    reviewed[position]=(number,True)
                                    to_review.discard(position)
                                    continue
                                if position not in missing and position not in to_review:continue
                                response=send(Channel=channel,Result={**due[name],'Prize':i,'Number':number,
                                    'Origin':('Rio' if key=='rio' else 'LOOK')+' · '+source})
                                if response:
                                    if position in to_review:
                                        reviewed[position]=(saved[position]['Number'],False)
                                        to_review.discard(position)
                                    missing.discard(position)
                count=7*len(due)
                matched=sum(same and pos in saved and saved[pos]['Number']==number
                            for pos,(number,same) in reviewed.items())
                detail=(' · em busca' if missing else '')+(f' · {matched} conferidos após OCR' if matched else '')
                status(key,f'{count-len(missing)}/{count} prêmios'+detail if count else 'Aguardando rodada')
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

def speak(inp,out,stop,notify=None):
    global whisper
    notify=notify or report
    try:
        if whisper is None:whisper=voice()
        notify('voice','Ouvindo · 3 s')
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
        notify('voice','Falha · OCR continua')

def feed(media,video,audio,stop,*,com_audio=True,finished=None,notify=None):
    notify=notify or status
    try:
        import av,numpy as np
        modes=(True,False) if com_audio and len(media.entradas)>1 else (com_audio,)
        for use_audio in modes:
            buf=np.empty(0,dtype=np.int16)
            start=None
            decoded=False
            try:
                for f in capturar(media,stop,com_audio=use_audio):
                    decoded=True
                    if isinstance(f,av.VideoFrame):
                        if video.full():
                            try:video.get_nowait()
                            except queue.Empty:pass
                        video.put((f.to_ndarray(format='bgr24'),f.time,time.monotonic()))
                    elif use_audio:
                        if start is None or abs(start+len(buf)/16000-f.time)>.2:
                            start=f.time
                            buf=np.empty(0,dtype=np.int16)
                        buf=np.concatenate((buf,f.to_ndarray().ravel()))
                        while len(buf)>=48000:
                            if not audio.full():audio.put((buf[:48000].astype(np.float32)/32768,start))
                            start+=3
                            buf=buf[48000:]
                return
            except Exception as ex:
                log.warning("Fim da captura %s",type(ex).__name__)
                if stop.is_set():return
                if use_audio and len(modes)>1 and not decoded:
                    notify('voice','Áudio indisponível · leitura pela imagem')
                    continue
                notify('youtube','Falha de captura · nova tentativa')
    finally:
        (finished if finished is not None else stop).set()

def slot_time(slot):
    from datetime import datetime
    return datetime.fromisoformat(slot['Day']+'T'+slot['Time']+':00-03:00').timestamp()

def federal_due(now):
    snapshot=state
    return any(s['Day']==snapshot['day'] and s['Name']=='FEDERAL'
               and -600<=now-slot_time(s)<1800 and not complete(s)
               for s in snapshot['slots'])

def ocr_window(snapshot,now):
    return sorted((s for s in snapshot['slots'] if s['Day']==snapshot['day']
                   and -600<=now-slot_time(s)<1800),
                  key=lambda s:slot_time(s),reverse=True)[:3]

def identify_live(media,snapshot,now):
    slot=live_slot(media.title,media.id,snapshot['slots'],snapshot['day'])
    if slot:
        if slot['Day']==snapshot['day'] and -3600<=now-slot_time(slot)<5100:
            if not any(a['Day']==slot['Day'] and not a['Name'].startswith('LOOK ') and
                       slot_time(slot)+1200<slot_time(a)<=now+600 for a in snapshot['slots']):
                return slot
        return None
    # Um título genérico só inicia a busca. A data e a rodada virão do próprio quadro.
    day=DATE.search(media.title or '')
    if day:
        stamp=parse('PT 12:00 '+day[0])
        if not stamp or stamp['Day']!=snapshot['day']:return None
    candidates=ocr_window(snapshot,now)
    if candidates:return {**candidates[0],'OCRHeader':True}

def select_live(jobs,prefer_federal,cancelled=lambda:False):
    from concurrent.futures import TimeoutError
    # Um título reconhecido tem prioridade sobre uma identificação ainda pendente.
    fallback=None
    errors=0
    for reader,job in jobs.items():
        while not cancelled():
            try:
                media,slot,error=job.result(timeout=.15)
                break
            except TimeoutError:
                continue
        else:
            return None,errors
        if cancelled():return None,errors
        errors+=int(error)
        if not media:continue
        if slot and (slot.get('OCRHeader') or prefer_federal and slot['Name']!='FEDERAL'):
            if not fallback or fallback[1].get('OCRHeader') and not slot.get('OCRHeader'):
                fallback=(media,slot,reader)
            continue
        return (media,slot,reader),errors
    return fallback,errors

def preview_name(selection):
    return f'frame-{selection}.jpg' if selection else 'frame.jpg'

def clear_preview(name):
    try:Path(name).unlink(missing_ok=True)
    except OSError:pass

def save_preview(frame,name='frame.jpg'):
    import cv2
    temporary=name+'.tmp'
    try:
        ok,image=cv2.imencode('.jpg',frame)
        if ok:
            image.tofile(temporary)
            os.replace(temporary,name)
    except OSError:
        pass

def monitor(media,channel,slot,reader,find_replacement=None,selection=None):
    import detector
    global placar
    preview=preview_name(selection)
    scope=scoped(channel,selection)
    def notify(key,value,**fields):
        return status(key,value,**scope,**fields)
    stop,finished=threading.Event(),threading.Event()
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
    strict=bool(slot and slot.get('OCRHeader'))
    header_deadline=time.monotonic()+30
    tasks=[]
    try:
        tasks=[threading.Thread(target=feed,args=(media,video,audio,stop),
                                kwargs={'com_audio':enabled,'finished':finished,'notify':notify},daemon=True)]
        if enabled:tasks.append(threading.Thread(target=speak,args=(audio,words,stop,notify),daemon=True))
        else:notify('voice','Desativada')
        for t in tasks:t.start()
        while watching(channel,selection) and (not finished.is_set() or not video.empty()) and state['prefs']['Voice']==enabled:
            if strict and time.monotonic()>header_deadline:break
            if find_replacement:
                replacement=find_replacement()
                if replacement:return replacement
            try:frame,pts,at=video.get(timeout=.4)
            except queue.Empty:continue
            if time.monotonic()-at>8:continue
            if not watching(channel,selection):break
            save_preview(frame,preview)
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
            now=time.time()
            if slot['Day']!=state['day'] or now>slot_time(slot)+5100:break
            if not strict and any(a['Day']==slot['Day'] and not a['Name'].startswith('LOOK ') and
                slot_time(slot)+1200<slot_time(a)<=now+600 for a in state['slots']):break
            messages=[]
            rounds=ocr_window(state,now) if strict else targets(slot,reader)
            if not rounds:break
            area=state['prefs']['Crop'] if reader==channel else None
            readings=board.read_all(frame,rounds,area,reader,None if strict else slot,require_date=strict)
            for a,(rows,msg) in zip(rounds,readings):
                check=checks.setdefault(a['Name'],Verify())
                messages.append(msg)
                if now<slot_time(a):continue
                if rows and strict:header_deadline=time.monotonic()+30
                hits=list(check.video(rows,pts))
                for vals,t in heard:hits.extend(check.speech(vals,t))
                audit.add(a,publish(channel,a,check,hits,selection=selection))
            summary=audit.summary(state['results'])
            if summary and summary!=audit_text:
                if notify('ocrCheck',summary) is not None:audit_text=summary
            notify('ocr',' • '.join(messages))
    finally:
        stop.set()
        active.clear()
        clear_preview(preview)
        for t in tasks:t.join(timeout=2)
        notify('voice','Em espera' if enabled else 'Desativada')
        notify('ocr','Em espera')

def live():
    from stream_capture import url_da_live
    from concurrent.futures import ThreadPoolExecutor
    retry_at={}
    with ThreadPoolExecutor(max_workers=3) as pool:
        while True:
            snapshot=state
            channel=snapshot['prefs']['Channel']
            selection=snapshot.get('selection',0)
            if not watching(channel,selection):
                time.sleep(.25)
                continue
            started=time.monotonic()
            retry_at={key:due for key,due in retry_at.items() if due>started and key[0]==selection}
            scope=scoped(channel,selection)
            def cancelled(channel=channel,selection=selection):return not watching(channel,selection)
            def probe(reader,stop,selection=selection):
                if stop():return None,None,False
                url=(url_da_live(config.URL_LIVE) if config.MODO_PLACAR else
                     'https://www.youtube.com/'+reader+'/live')
                try:
                    media=resolver(url,cancelled=stop)
                    if not media or stop():return None,None,False
                    if config.MODO_PLACAR:return media,None,False
                    item=identify_live(media,state,time.time())
                    if item and retry_at.get((selection,reader,media.id),0)<=time.monotonic():
                        return media,item,False
                    return None,None,False
                except Exception as exc:
                    log.warning('Consulta %s %s',reader,type(exc).__name__)
                    return None,None,True
            try:
                priority=not config.MODO_PLACAR and federal_due(time.time())
                candidates=[channel] if config.MODO_PLACAR else ordered(channel,priority)
                done=threading.Event()
                def stop_initial(done=done,cancelled=cancelled):return done.is_set() or cancelled()
                jobs={reader:pool.submit(probe,reader,stop_initial) for reader in candidates}
                try:
                    current,errors=select_live(jobs,priority,cancelled)
                finally:
                    done.set()
                    for pending in jobs.values():pending.cancel()
                if cancelled():continue
                if not current:
                    status('youtube','Falha na consulta' if errors==len(candidates) else 'Aguardando live da rodada',**scope)

                searches={}
                searching_done=threading.Event()
                again=0
                def stop_search(done=searching_done,cancelled=cancelled):return done.is_set() or cancelled()
                def find_replacement():
                    nonlocal again
                    prefer_federal=federal_due(time.time()) and label!='FEDERAL'
                    if not searches and time.monotonic()>=again:
                        again=time.monotonic()+config.INTERVALO_LIVE
                        candidates=ordered(channel,True) if prefer_federal else ([channel] if reader!=channel else [])
                        searches.update({c:pool.submit(probe,c,stop_search) for c in candidates if c!=reader})
                    for c,job in list(searches.items()):
                        if not job.done():continue
                        del searches[c]
                        source,item,_=job.result()
                        if not source or item.get('OCRHeader') or cancelled():continue
                        same_round=item['Name']==slot['Name']
                        if (prefer_federal and item['Name']=='FEDERAL') or (c==channel and same_round):
                            return source,item,c
                try:
                    captured=False
                    while current and not cancelled():
                        captured=True
                        media,slot,reader=current
                        label='Placar' if config.MODO_PLACAR else 'Identificando quadro' if slot.get('OCRHeader') else slot['Name']
                        status('youtube','Ao vivo · '+label+' · '+reader,Reader=reader,**scope)
                        capture_started=time.monotonic()
                        current=monitor(media,channel,slot,reader,
                            None if config.MODO_PLACAR else find_replacement,selection)
                        if not current and slot and (slot.get('OCRHeader') or time.monotonic()-capture_started<5):
                            retry_at[(selection,reader,media.id)]=time.monotonic()+30
                    if not cancelled() and captured:
                        status('youtube','Aguardando live da rodada',**scope)
                finally:
                    searching_done.set()
                    for pending in searches.values():pending.cancel()
            except Exception as ex:
                log.warning('Live %s',type(ex).__name__)
                status('youtube','Falha na captura · nova tentativa',**scope)
            end=max(time.monotonic()+1,started+config.INTERVALO_LIVE)
            while not cancelled() and time.monotonic()<end:time.sleep(.25)


def run():
    global state,board
    state=send()
    for path in Path('.').glob('frame*.jpg'):
        if re.fullmatch(r'frame(?:-\d+)?\.jpg',path.name):
            clear_preview(path)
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
                obs_status=obs.sync(state)
                report('obs',obs_status+(' · '+obs.receipt if obs.receipt else ''))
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
    if not config.MODO_PLACAR:
        status('ocr','Carregando modelo')
        board=Board()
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
