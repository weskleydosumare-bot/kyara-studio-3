"""Horário de divulgação extraído do título, em UTC-3."""
from datetime import datetime, timezone, timedelta, date
from collections import Counter, defaultdict
import os,json, re, subprocess, sys
ZONE=timezone(timedelta(hours=-3))
CHANNELS=["@BomPalpiteOficial","@PalpiteDoPeba","@CanalFelicidadeJB","@FelipeJB123","@JB.palpites","@palpitesdoxerifaojb"]
SLOT=re.compile(
    r'\b(FEDERAL|CORUJINHA|CORUJA|COR|PPT|PTM|PTV|PTN|PT|LOOK)'
    r'(?:\b|(?=\d{1,2}\s*[:h]\s*\d{2}(?!\d)))',
    re.I,
)
TIME=re.compile(r'(?<!\d)(\d{1,2})\s*[:h]\s*(\d{2})h?\s*(AM|PM)?(?!\d)',re.I)
DATE=re.compile(r'\b(\d{1,2})/(\d{1,2})/((?:20)?\d\d)\b')

def parse(title,video=''):
    title=title or ''
    slot=SLOT.search(title)
    when=TIME.search(title)
    stamp=DATE.search(title)
    if not slot or not when or not stamp:return
    name=slot[1].upper()
    h,m,period=when.groups()
    a,b,y=map(int,stamp.groups())
    if y<100:y+=2000
    if period:a,b=b,a
    try:
        h=int(h)
        if period:h=h%12+(12 if period.upper()=='PM' else 0)
        dt=datetime(y,b,a,h,int(m),tzinfo=ZONE)
    except ValueError:return
    if name.startswith('COR'):name='COR'
    if name=='LOOK':name=f'LOOK {h:02d}'
    return dict(Name=name,Time=dt.strftime('%H:%M'),Day=str(dt.date()),Source='Canal',Video=video)

def live_slot(title,video,slots,today):
    """O título datado pode identificar a rodada ao vivo sem anunciar a hora."""
    title=title or ''
    item=parse(title,video)
    if item or TIME.search(title):return item
    names=SLOT.findall(title)
    if len(names)!=1 or names[0].upper()=='LOOK' or len(DATE.findall(title))!=1:
        return
    if re.search(r'[:0-9]',DATE.sub('',title)):return
    name=names[0].upper()
    if name.startswith('COR'):name='COR'
    candidates=[s for s in slots if s['Day']==today and s['Name']==name]
    if len(candidates)!=1:return
    item=parse(title+' '+candidates[0]['Time'],video)
    if item and item['Day']==today:return item

def merge_catalogs(catalogs,today):
    by_slot=defaultdict(list)
    for channel,entries in catalogs.items():
        for item in schedule(entries,today):
            by_slot[item['Day'],item['Name']].append((channel,item))
    merged=[]
    for items in by_slot.values():
        direct=[(ch,i) for ch,i in items if i['Source']=='Canal']
        pool=direct or items
        times=Counter(i['Time'] for ch,i in pool)
        ch,slot=max(pool,key=lambda v:times[v[1]['Time']])
        merged.append(dict(slot,Source='Canal · '+ch) if direct else slot)
    return merged

def schedule(entries,today):
    days=[date.fromisoformat(today)+timedelta(days=n) for n in (0,1)]
    direct={}
    history=defaultdict(dict)
    for e in entries:
        item=parse(e.get('title',''),e.get('id',''))
        if not item: continue
        d=date.fromisoformat(item['Day'])
        if d in days:
            direct.setdefault((d,item['Name']),item)
        elif d<days[0] and (days[0]-d).days<=35:
            history[d.weekday(),item['Name']][d]=item['Time']
    for d in days:
        for (wd,name),hist in history.items():
            if wd!=d.weekday() or len(hist)<2:continue
            t,count=Counter(hist.values()).most_common(1)[0]
            if count>len(hist)//2:
                direct.setdefault((d,name),dict(Name=name,Time=t,Day=str(d),Video='',Source='Estimativa · histórico'))
    return list(direct.values())

def background_flags():
    # Agenda e gravações não disputam a prioridade normal da captura e do OBS.
    if os.name != 'nt':
        return 0
    return subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS


def catalog(channel, *, parada=None, max_entries=45):
    from stream_capture import executar_consulta
    # A agenda consulta só os vídeos recentes para não disputar tempo com o leitor ao vivo.
    result=executar_consulta([sys.executable,'-m','yt_dlp','--ignore-config','--no-warnings','--flat-playlist',
        '--playlist-end',str(max_entries),'--dump-single-json','--socket-timeout','6','--extractor-retries','0','--retries','0',
        '--extractor-args','youtube:lang=pt','--','https://www.youtube.com/'+channel+'/streams'],
        parada=parada,creationflags=background_flags(),timeout=40)
    if result is None:return []
    result.check_returncode()
    return [e for e in json.loads(result.stdout)['entries'] if e]


def catalog_live_ids(entries):
    from stream_capture import url_do_video
    visible=[]
    for entry in entries:
        status=entry.get('live_status')
        is_live=status=='is_live' or status is None and entry.get('is_live') is True
        video=entry.get('id')
        if is_live and entry.get('availability') in (None,'public') and url_do_video(video):
            visible.append(video)
    return tuple(dict.fromkeys(visible))


def archived_frame(video, fractions=(.96,.92,.88), *, parada=None):
    import cv2, numpy as np, config
    from stream_capture import Entrada, entrada_ffmpeg, executar_consulta, recusa_consulta_youtube, url_do_video
    from urllib.parse import urlsplit
    watch=url_do_video(video)
    if not watch:return
    p=executar_consulta([sys.executable,'-m','yt_dlp','--ignore-config','--no-playlist','--no-warnings',
       '--skip-download','-J','--socket-timeout','8','--extractor-retries','0','--js-runtimes','deno',
       '-f','bv[height<=720]/b[height<=720]','--',
       watch],parada=parada,creationflags=background_flags(),timeout=35,
       text=True,encoding='utf-8',errors='replace')
    if p is None:return
    if p.returncode:
        if recusa := recusa_consulta_youtube(p.stderr):
            raise recusa
        p.check_returncode()
    info=json.loads(p.stdout)
    if info.get('live_status')!='was_live' or not info.get('duration'):return
    source=info.get('url','')
    if urlsplit(source).scheme not in ('http','https'):return
    entrada=Entrada(source, info.get('http_headers') or {})
    for part in fractions:
        try:
            frame=executar_consulta([config.FFMPEG,'-v','error','-nostdin','-ss',str(round(info['duration']*part)),
                *entrada_ffmpeg(entrada),'-map','0:v:0','-an','-frames:v','1','-c:v','png','-f','image2pipe','pipe:1'],
                parada=parada,creationflags=background_flags(),timeout=25)
        except subprocess.TimeoutExpired:
            continue
        if frame is None:return
        if frame.returncode==0 and frame.stdout:
            img=cv2.imdecode(np.frombuffer(frame.stdout,dtype=np.uint8),cv2.IMREAD_COLOR)
            if img is not None: yield img
