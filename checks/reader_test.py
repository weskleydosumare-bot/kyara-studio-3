"""Validação offline. Usa dados sintéticos e não se conecta ao OBS ou ao YouTube."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'motor'))
from board import Verify,animal
from channel import parse,schedule
from stream_capture import FluxoAoVivo,Midia
from io import BytesIO
import queue,threading
import main
import numpy as np

def run():
    assert animal("0100")==25 and animal("0194")==24
    v=Verify('FEDERAL')
    assert not list(v.video({2:("0194",.84)},1))
    assert not list(v.speech({"194"},0))
    assert list(v.speech({"0194"},0))==[(2,"0194","OCR + voz")]
    assert not list(v.video({2:("0194",.98)},2))
    assert not list(v.video({2:("0194",.99)},3))
    assert list(v.video({7:("982",.98)},10))==[(7,"982","OCR")]
    assert not list(v.video({7:("982",.96)},11))
    assert not list(v.video({1:("0001",.8)},12))
    assert not list(v.speech({"0001"},50))
    a=parse('PPT 09:20 23/12/2026','id')
    assert a['Time']=='09:20' and a['Day']=='2026-12-23'
    assert not parse('PT sem data ou horário')
    assert parse('PT 02:20 PM 12/23/2026')['Time']=='14:20'
    assert schedule([{'title':'PPT 09:20 23/12/2026','id':'id'}],a['Day'])==[a]
    pipe=FluxoAoVivo(BytesIO(b'teste'))
    assert not pipe.seekable() and not hasattr(pipe,'seek') and pipe.read(5)==b'teste'
    q=queue.Queue()
    out=queue.Queue()
    end=threading.Event()
    class MockVoice:
        def transcribe(self,block,**kwargs):
            assert len(block)==48000 and kwargs['language']=='pt'
            end.set()
            return [type('Segment',(),{'text':transcript})()],None
    main.whisper=MockVoice()
    main.state={'prefs':{'Voice':True}}
    main.report=lambda *args,**kwargs:None
    for transcript,expected in (
        ('zero um nove quatro',{'0194'}),
        ('4-3-2-1',{'4321'}),
        ('prêmio 1, 4-3-2-1',{'4321'}),
        ('prêmio 1: 4321',{'4321'}),
        ('prêmio 1 - 4321',{'4321'}),
        ('prêmio 1: 12 34',{'1234'}),
        ('prêmio 1, quatro três dois um',{'4321'}),
        ('prêmio 1, 4-3 2 1',{'4321'}),
        ('prêmio 2, 0, 1, 9, 4',{'0194'}),
        ('prêmio 4, 3, 2, 1',{'4321'}),
        ('prêmios 1234, 4321',{'1234','4321'}),
        ('um dois 3-4',{'1234'}),
        ('0 - 1 - 9 - 4',{'0194'}),
        ('0, 0, 0, 7',{'0007'}),
        ('doze trinta e quatro',{'1234'}),
        ('1.234 e 096',{'1234','096'}),
        ('23/12/2026 às 14:20',set()),
        ('23.12.2026 e 23 / 12 / 2026',set()),
        ('2026-12-23 e 23-12-2026',set()),
        ('23-12-2026, 4321',{'4321'}),
        ('23 de dezembro de 2026 às 14:20',set()),
        ('23 12 2026',set()),
        ('datas 12/01, 15/02',set()),
        ('2/3, 4-5 6 7',{'4567'}),
        ('dia 1-2, 3, 4',set()),
        ('às quatorze vinte',set()),
        ('às 14:5, 6-7 8',set()),
        ('12h30, 15:40 e 21:35:10',set()),
        ('12-34, 1234–5678 e 1-2',set()),
        ('1-2, 3-4',set()),
        ('prêmios 1-2, 3, 4',set()),
        ('grupo 1, 2, 3-4',set()),
        ('1, 2, 3, 4, 5, 6, 7',set()),
        ('1-2-3-4-5-6',set()),
        ('23/12/2026 às 14:20, prêmio 4-3-2-1',{'4321'}),
    ):
        end.clear()
        q.put((np.zeros(48000,dtype=np.float32),1.5))
        main.speak(q,out,end)
        actual=out.get_nowait()
        assert actual==(expected,1.5),(transcript,actual)
        if transcript=='prêmio 1, 4-3 2 1':
            uncertain=Verify('PPT')
            assert not list(uncertain.video({1:('4321',.84),2:('1432',.84)},2))
            assert list(uncertain.speech(*actual))==[(1,'4321','OCR + voz')]
    print('OK · OCR, voz simulada, zeros, janela, agenda, pipe e deduplicação')

if __name__=='__main__':
    run()

from channel import merge_catalogs,CHANNELS
day='2026-12-23'
sample=['Ao Vivo -PT- 14:20H - 23/12/26','PT 14:20 | 23/12/2026',
'Resultado PT Rio 14:20 – Resultado do Jogo do Bicho PT Rio 14:20 - 23/12/2026',
'PT- RJ - 14:20 23/12/2026','PT-RIO 14h15 | 23/12/2026']
cats={c:[{'title':a,'id':str(j)}] for j,(c,a) in enumerate(zip(CHANNELS,sample))}
assert all(parse(t)['Name']=='PT' and parse(t)['Day']==day for t in sample)
assert parse('CORUJA-RJ e LOOK-GO 21:30 | 22/12/2026')['Name']=='COR'
assert parse('LOTERIA FEDERAL AO VIVO - 20:00 23/12/2026')['Name']=='FEDERAL'
assert parse('Corujinha Rio 21:30 – 22/12/2026')['Name']=='COR'
assert parse('LOOK-GO 14h20 23/12/2026')['Name']=='LOOK 14'
assert parse('PTN19:30 26/12/2026')['Time']=='19:30'
assert parse('LOOK19h20 26/12/2026')['Name']=='LOOK 19'
assert not parse('PTNABC19:30 26/12/2026')
assert not parse('PTN1930 26/12/2026')
assert merge_catalogs(dict(reversed(list(cats.items()))),day)[0]['Time']=='14:20'
assert merge_catalogs({CHANNELS[4]:cats[CHANNELS[4]]},day)[0]['Time']=='14:15'
assert merge_catalogs({c:cats[c] for c in (CHANNELS[4],CHANNELS[0])},day)[0]['Time']=='14:15'
print('6 canais, data curta, Federal, LOOK, maioria, desempate e fonte única OK')

from board import Board, XERIFAO_HEADINGS
reader=Board.__new__(Board)
fed=dict(Name='FEDERAL',Time='20:00',Day=day)
for title,count in [('LOTERIA FEDERAL 23/12/2026',1),('LOTERIA FEDERAL 22/12/2026',0),
 ('LOOK-GO 18h20 23/12/2026',0),('FEDERAL 21:30 23/12/2026',0),('FEDERAL',0)]:
    reader.scan=lambda *a:[(title,.99),('0194',.99),('24',.99)]+[('',0)]*12
    assert len(reader.read(None,fed,None,CHANNELS[4])[0])==count
reader.scan=lambda *a:[('FEDERAL 21:30 23/12/2026',.99),('0194',.99),('24',.99)]+[('',0)]*12
rows,reason=reader.read(None,fed,None,CHANNELS[4])
assert not rows and reason=='FEDERAL · quadro 21:30 · agenda 20:00'
print('Federal com data sem hora, dia trocado, outra loteria e hora divergente OK')

ptn=dict(Name='PTN',Time='19:30',Day='2026-12-26')
values=[('PTN19:30',.99),('3519',.99),('05',.99)]+[('',0)]*12
assert Board.decode(values,ptn,0,ptn)[0]=={1:('3519',.99)}
wrong_time=dict(ptn,Time='19:20')
assert Board.decode(values,wrong_time,0,wrong_time)==({},'PTN · quadro 19:30 · agenda 19:20')
assert not Board.decode(values,ptn,0,ptn,require_date=True)[0]
print('Cabeçalho do PTN lido sem espaço, com conferência de data e hora')

from board import OcrAudit
ppt=dict(Day=day,Time="09:20",Name="PPT")
look=dict(ppt,Name="LOOK 09")
main.state={'day':day,'slots':[ppt,look]}
assert main.targets(ppt,CHANNELS[2])==[ppt,look]
assert main.targets(ppt,CHANNELS[1])==[ppt]
assert main.targets(look,CHANNELS[2])==[look]
look19=dict(Name='LOOK 19',Time='19:20',Day=ptn['Day'])
main.state={'day':ptn['Day'],'slots':[wrong_time,look19]}
source=Midia('ptn-test',(),title='PTN19:30 26/12/2026')
announced=main.identify_live(source,main.state)
assert announced and announced['Time']=='19:30'
assert main.live_targets(announced,main.state)[0]==announced
assert any(s['Name']=='LOOK 19' for s in main.live_targets(announced,main.state))
assert main.targets(announced,CHANNELS[0])==[wrong_time,look19]
assert Board.decode(values,wrong_time,0,announced,live=True)[0]=={1:('3519',.99)}
main.state={'day':day,'slots':[ppt,look]}
print('O quadro ao vivo pode divergir da hora do título ou da agenda')
entry=[('0194',.99),('24',.99)]+[('',0)]*12
def plate(title,stamp):
    return [(title,.99)]+entry+[(stamp,.99)]
stamp=day[8:]+'/'+day[5:7]+'/'+day[:4]
reader=Board.__new__(Board)
calls=[]
def scan(*args):
    calls.append(args[2])
    return plate("LOOK - 09:20",stamp)
reader.scan=scan
crop=[.01,.14,.98,.75]
pair=reader.read_all(None,[ppt,look],crop,CHANNELS[2],ppt)
assert calls==[None,crop,None,crop] and not pair[0][0] and 1 in pair[1][0]
for title,bad_day in [('PPT RIO - 09:20',stamp),('LOOK - 09:20','01/01/2000'),
                      ('LOOK - 11:20',stamp),('BOA SORTE - 09:20',stamp)]:
    assert not Board.decode(plate(title,bad_day),look,2,ppt)[0]
assert Board.decode(plate('PPT RIO - 09:20',stamp),ppt,2,ppt)[0]
short=[('LoOK',.52)]+entry+[('LOOK',.99),('PPT',.99)]
assert Board.decode(short,look,0,ppt)[0]
for announced in (None,dict(ppt,Day='2000-01-01'),dict(ppt,Name='PTM'),dict(ppt,Time='09:30')):
    assert not Board.decode(short,look,0,announced)[0]
for heading in ['LOOK 08:20','LOOK 10:20','LOOK 01/01/2000','PTM']:
    assert not Board.decode([(heading,.99)]+short[1:],look,0,ppt)[0]
assert not Board.decode(short[:-1]+[('PPT',.70)],look,0,ppt)[0]
assert Board.decode([('-PPT',.82)]+entry+[('PPT',.99)],ppt,0,ppt)[0]
assert not Board.decode([('PPT',.99)]+entry+[('PPT',.99)],ppt,0,None)[0]
audit=OcrAudit()
audit.add(look,[(1,'0194','OCR'),(1,'0194','OCR'),(2,'0100','OCR + voz')])
records=[dict(look,Prize=1,Origin='LOOK · Fácil',Number='0194'),
         dict(look,Prize=2,Origin='OCR',Number='0100'),
         dict(ppt,Prize=1,Origin='Rio · Fácil',Number='0100')]
assert '2/7 lidos · 1 igual ao portal' in audit.summary(records)
assert 'divergentes' not in audit.summary(records)
records[0]['Number']='0001'
assert '1 divergente' in audit.summary(records)
assert 'portal' not in audit.summary([records[1]])
print('Alternância no mesmo quadro, título datado, vinheta, recorte e auditoria independente OK')


def testar_conferencia_automatica_de_posicao():
    from types import SimpleNamespace
    from unittest.mock import patch

    class EndTest(BaseException):
        pass

    slot=dict(Day=day,Name='PTM',Time='11:20')
    channel=CHANNELS[5]
    numbers=('3013','0036','9247','0319','2415','5030','108')
    rows=[dict(slot,Prize=i,Number=n,Origin='Rio · Certo') for i,n in enumerate(numbers,1)]
    pending=dict(slot,Prize=1,Number='0036',Origin='OCR')
    snapshot=dict(day=day,slots=[slot],results=rows,pending=[dict(Result=pending)],
                  prefs=dict(Channel=channel,Running=True),captureID='cap')

    def stop(_seconds):
        raise EndTest

    clock=SimpleNamespace(time=lambda:main.slot_time(slot)+60,sleep=stop)
    for third in ('3013','0036'):
        sources={'Certo':'3013','Fácil':'3013','Loterias':third}
        portal=SimpleNamespace(SOURCES=sources,parse_page=lambda source,body,stamp:{'PTM':{1:sources[source]}})
        with patch.object(main,'state',snapshot), patch.object(main,'time',clock), \
             patch('look.get_one',return_value=b'placar'), patch.object(main,'capture_status'), \
             patch.object(main,'send',return_value=True) as send:
            try:main.portal_monitor('rio',portal)
            except EndTest:pass
        if third=='3013':
            send.assert_called_once_with(Op='reconcile-result',Channel=channel,CaptureID='cap',Ack=True,
                                         Result=dict(slot,Prize=1,Number='3013'),ExpectedNumber='3013',
                                         ExpectedPending='0036',ReviewSources=['Certo','Fácil','Loterias'])
        else:
            send.assert_not_called()

    hits=[(1,'3013','OCR')]
    with patch.object(main,'state',snapshot), patch.object(main,'send',return_value=True) as send:
        assert main.publish(channel,slot,Verify('PTM'),hits,capture_id='cap',preview_id='imagem')==hits
    assert send.call_args.kwargs['Op']=='reconcile-result'
    assert send.call_args.kwargs['ExpectedPending']=='0036'
    assert send.call_args.kwargs['ExpectedNumber']=='3013'


testar_conferencia_automatica_de_posicao()
print('Conferência automática · portais concordantes e OCR da live, com preservação da divergência real.')

from channel import live_slot
from concurrent.futures import Future
assert len(CHANNELS)==len(set(CHANNELS))==6
assert CHANNELS[-1]=='@palpitesdoxerifaojb'
assert live_slot('Federal ao vivo 23/12/26','id',[fed],day)['Time']=='20:00'
for wrong in ('FEDERAL 24/12/26','FEDERAL 23/12/26 e LOOK','FEDERAL','FEDERAL 23/12/26 21h'):
    assert not live_slot(wrong,'id',[fed],day)
numbers='3701 9844 7417 0704 9054 0720 822'.split()
lines=[x for n in numbers for x in [(n,.99),(str(animal(n)),.99)]]
reader=Board.__new__(Board)
for ch in range(5):
    title='LOTERIA FEDERAL 23/12/2026' if ch not in (0,2) else 'FEDERAL 20:00'
    def federal_scan(frame,layout,area):
        if ch==4:assert layout[0]==(32,37,212,54)
        if ch==2:assert layout[0]==(126,6,368,32)
        return [(title,.98)]+lines
    reader.scan=federal_scan
    rows,_=reader.read(None,fed,None,CHANNELS[ch],fed)
    assert [n for i,n,o in Verify(fed['Name']).video(rows,1)]==numbers
    for title in ('FEDERAL 22/12/2026','FEDERAL 21:30 23/12/2026','LOOK 20:00'):
        assert not reader.read(None,fed,None,CHANNELS[ch],fed)[0]
title='PPT 09:20 23/12/26'
header_count=len(XERIFAO_HEADINGS)
sixth=[(title,.99)]+[('',.1)]*(header_count-1)+lines*3
reader.scan_sixth=lambda frame,crop:sixth
assert len(reader.read(None,ppt,None,CHANNELS[5])[0])==7
sixth[header_count+14:header_count+16]=[('9999',.99),('25',.99)]
assert 1 not in reader.read(None,ppt,None,CHANNELS[5])[0]
sixth[1]=('LOOK 09:20 23/12/26',.99)
assert not reader.read(None,ppt,None,CHANNELS[5])[0]
sixth=[('FEDERAL 23/12/2026',.99)]+[('',.1)]*(header_count-1)+lines*3
assert len(reader.read(None,fed,None,CHANNELS[5])[0])==7
sat=dict(fed,Day='2026-12-26',Time='21:30')
lk=dict(sat,Name='LOOK 21',Time='21:20')
main.state={'day':sat['Day'],'slots':[sat,lk],'results':[]}
start=main.slot_time(sat)
assert main.targets(sat,CHANNELS[4])==[sat,lk]
jobs={}
for ch,item in [(0,lk),(4,sat)]:
    jobs[ch]=Future()
    jobs[ch].set_result(('video',item,False))
assert main.select_live(jobs)[0][1]==lk
jobs[0]=Future()
jobs[0].set_result(('video',dict(lk,OCRHeader=True),False))
assert main.select_live(jobs)[0][1]==sat
assert main.select_live({0:jobs[0]})[0][1]['OCRHeader']
slow=Future()
ready=Future()
ready.set_result(('alternativo',lk,False))
print('Federal 7/7, reserva e sexto canal OK')

# Uma live da LOOK já está em exibição quando a Federal entra no ar.
from unittest.mock import patch

def guardian_progress():
    sent=[]
    clock=[100]
    def notify(key,value):
        sent.append((key,value))
        return True
    with patch.object(main.time,'monotonic',side_effect=lambda:clock[0]):
        pulse=main.heartbeat(notify,'readerPulse',5)
        pulse();pulse()
        clock[0]=104;pulse()
        assert sent==[('readerPulse','')]
        clock[0]=105;pulse()
        assert len(sent)==2
        # A confirmação do servidor é necessária para espaçar os sinais.
        retry=main.heartbeat(lambda *args:None,'readerPulse')
        retry();retry()
    print('Guardian · sinal de progresso limitado à própria rotina e sem dados da live')

guardian_progress()
import time

with patch.object(main.time,'monotonic',side_effect=[0,2]):
    assert main.select_live({CHANNELS[0]:slow,CHANNELS[1]:ready})==(
        ('alternativo',lk,CHANNELS[1]),0)
assert not slow.done()

def direct_video_after_channel_reply(channel_timeout):
    from stream_capture import TempoConsultaYouTube
    preferred=CHANNELS[0]
    direct='https://www.youtube.com/watch?v=AbC_0123-xY'
    queries=[]

    class EndTest(BaseException):pass

    def resolve(url,*,parada):
        queries.append(url)
        if url!=direct:
            if channel_timeout:raise TempoConsultaYouTube('Consulta vencida')
            return None
        return Midia('AbC_0123-xY',(),title='LOOK 21:20 26/12/26')

    def play(media,channel,slot,reader,*args,**kwargs):
        assert (media.id,slot['Name'],reader)==('AbC_0123-xY','LOOK 21',preferred)
        assert media.announced
        raise EndTest

    announced=dict(lk,Source='Canal · '+preferred,Video='AbC_0123-xY')
    snapshot={'day':lk['Day'],'slots':[announced],'results':[],
              'prefs':{'Running':True,'Channel':preferred}}
    with patch.object(main,'state',snapshot),patch.object(main,'ordered',return_value=[preferred]), \
         patch.object(main,'resolver',resolve),patch.object(main,'monitor',play):
        try:main.live()
        except EndTest:pass
    assert queries==['https://www.youtube.com/'+preferred+'/live',direct]

direct_video_after_channel_reply(True)
direct_video_after_channel_reply(False)

preferred=CHANNELS[0]
seen='AbC_0123-xY'
next_id='AbC_0123-xZ'
announcements={'day':lk['Day'],'slots':[
    dict(lk,Source='Canal · '+preferred,Video=seen),
    dict(lk,Name='LOOK 23',Time='23:20',Source='Canal · '+preferred,Video=next_id),
    dict(lk,Source='Canal · '+CHANNELS[1],Video='AbC_0123-xW'),
]}
with patch.object(main.time,'time',return_value=main.slot_time(lk)):
    assert main.announced_video(preferred,announcements)==seen
    assert main.announced_video(preferred,announcements,{seen})==next_id
    assert main.announced_video(CHANNELS[2],announcements) is None

print('O vídeo anunciado cobre o canal que respondeu sem live e o timeout; a consulta alterna anúncios do mesmo canal')

def handoff():
    observed=[]
    active=threading.Event()
    class EndTest(BaseException):pass
    def resolve(url,*,parada):
        if CHANNELS[0] in url:return Midia('look',(),title='LOOK 21:20 26/12/26')
        if active.is_set() and CHANNELS[4] in url:
            return Midia('federal',(),title='Federal ao vivo 26/12/2026')
    def play(media,preferred,item,reader,find,*,capture_id,preview_id):
        observed.append((media.id,reader))
        if media.id=='federal':raise EndTest
        active.set()
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            next_live=find()
            if next_live:return next_live
            time.sleep(.01)
        raise EndTest
    main.state.update(results=[],prefs={'Running':True,'Channel':CHANNELS[0]})
    with patch.object(main,'resolver',resolve),patch.object(main,'monitor',play), \
         patch.object(main,'report',lambda *a,**kw:None), \
         patch.object(main.config,'INTERVALO_LIVE',0), \
         patch.object(main.time,'time',lambda:start-3600):
        try:main.live()
        except EndTest:pass
    assert observed==[('look',CHANNELS[0]),('federal',CHANNELS[4])]
handoff()
print('Troca automática da LOOK em andamento para a Federal OK')

def preferred_handoff():
    observed=[]
    previews=[]
    ready=threading.Event()
    class EndTest(BaseException):pass
    def resolve(url,*,parada):
        if CHANNELS[0] in url and ready.is_set():return Midia('preferido',(),title='LOOK 21:20 26/12/26')
        if CHANNELS[1] in url:return Midia('reserva',(),title='LOOK 21:20 26/12/26')
    def play(media,preferred,item,reader,find,*,capture_id,preview_id):
        observed.append((media.id,reader))
        previews.append(preview_id)
        if media.id=='preferido':raise EndTest
        ready.set()
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            following=find()
            if following:return following
            time.sleep(.01)
        raise EndTest
    snapshot={'day':lk['Day'],'slots':[lk],'results':[], 'captureID':'preferencia',
              'prefs':{'Running':True,'Channel':CHANNELS[0]}}
    with patch.object(main,'state',snapshot),patch.object(main,'resolver',resolve), \
         patch.object(main,'monitor',play),patch.object(main,'report',lambda *a,**kw:None), \
         patch.object(main.config,'INTERVALO_LIVE',0),patch.object(main.time,'time',lambda:main.slot_time(lk)+5):
        try:main.live()
        except EndTest:pass
    assert observed==[('reserva',CHANNELS[1]),('preferido',CHANNELS[0])]
    assert len(set(previews))==2 and all(len(value)==32 for value in previews)
preferred_handoff()

def handoff_to_announced_video_while_old_live_continues():
    preferred=CHANNELS[0]
    current_id='AbC_0123-xY'
    next_id='DeF_4567-zW'
    prefix='Canal · '+preferred
    pt=dict(Name='PT',Day=lk['Day'],Time='14:20',Source=prefix,Video=current_id)
    look=dict(pt,Name='LOOK 14',Video='')
    ptv=dict(pt,Name='PTV',Time='16:20',Video=next_id)
    completed=[dict(item,Prize=i) for item in (pt,look) for i in range(1,8)]
    active=threading.Event()
    current_probed=threading.Event()
    observed=[]
    class EndTest(BaseException):pass

    def resolve(url,*,parada):
        if parada.is_set():return
        if url=='https://www.youtube.com/watch?v='+next_id:
            return Midia(next_id,(),title='PTV 16:20 26/12/2026')
        if preferred in url:
            if active.is_set():current_probed.set()
            return Midia(current_id,(),title='PT 14:20 26/12/2026')

    def play(media,preferred,item,reader,find,*,capture_id,preview_id,can_switch=None,accept_video=None):
        observed.append((media.id,can_switch is not None and accept_video is not None))
        if media.id==next_id:raise EndTest
        active.set()
        if find([pt]) is not None or current_probed.wait(.15):
            observed.append('procurou com a LOOK incompleta')
            raise EndTest
        main.state['results']=completed
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            next_live=find([pt])
            if next_live:return next_live
            time.sleep(.01)
        raise EndTest

    snapshot={'day':pt['Day'],'slots':[pt,look,ptv],'results':completed[:-1],
              'focus':pt,'pair':look,'prefs':{'Running':True,'Channel':preferred}}
    with patch.object(main,'state',snapshot),patch.object(main,'resolver',resolve), \
         patch.object(main,'monitor',play),patch.object(main,'report',lambda *a,**kw:None), \
         patch.object(main.config,'INTERVALO_LIVE',0),patch.object(main.time,'time',lambda:main.slot_time(ptv)):
        try:main.live()
        except EndTest:pass
    assert observed==[(current_id,False),(next_id,True)],observed

handoff_to_announced_video_while_old_live_continues()
print('A dupla termina antes da troca para o próximo vídeo anunciado no mesmo canal')

# Uma consulta pendente perde a vez na troca e o processo anterior é encerrado.
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
from stream_capture import ErroCaptura,TransmissaoEncerrada,executar_consulta,resolver

video_url='https://www.youtube.com/watch?v=AbC_0123-xY'
for live_status in ('is_upcoming','was_live','post_live','not_live','is_live',None):
    info={'id':'AbC_0123-xY','live_status':live_status,'is_live':True,'url':'https://example.test/live.m3u8'}
    process=subprocess.CompletedProcess([],0,json.dumps(info),'')
    with patch('stream_capture.executar_consulta',return_value=process):
        assert bool(resolver(video_url))==(live_status in ('is_live',None))

for video,live_status,ended in [('AbC_0123-xY','was_live',True),('AbC_0123-xZ','post_live',False),
                                ('AbC_0123-xY','is_upcoming',False)]:
    info={'id':video,'live_status':live_status,'was_live':True,'url':'https://example.test/live.m3u8'}
    process=subprocess.CompletedProcess([],0,json.dumps(info),'')
    with patch('stream_capture.executar_consulta',return_value=process):
        try:
            assert resolver(video_url,confirmar_fim=True) is None and not ended
        except TransmissaoEncerrada:
            assert ended

checks=iter((True,False))
assert main.select_live({CHANNELS[0]:Future()},lambda:next(checks,False))==(None,0)
stop=threading.Event()
launched=threading.Event()
processes=[]
real_popen=subprocess.Popen
def launch(*args,**opts):
    process=real_popen(*args,**opts)
    processes.append(process)
    launched.set()
    return process
with ThreadPoolExecutor(max_workers=1) as pool, patch('stream_capture.subprocess.Popen',side_effect=launch):
    job=pool.submit(executar_consulta,[sys.executable,'-c','import time; time.sleep(10)'],timeout=10,parada=stop)
    try:assert launched.wait(4)
    finally:stop.set()
    assert job.result(timeout=4) is None
    assert processes[0].poll() is not None
print('Retorno ao canal preferencial e cancelamento da consulta antiga OK')

from urllib.error import HTTPError
class WorkerExited(BaseException):pass
shutdown_order=[]
def exit_worker(code):
    shutdown_order.append(('exit',code))
    raise WorkerExited()
with patch.object(main,'url','http://127.0.0.1:18863',create=True), \
     patch.object(main,'token','ensaio',create=True), \
     patch.object(main.http,'open',side_effect=HTTPError('local',403,'token encerrado',{},None)), \
     patch.object(main,'encerrar_consultas',side_effect=lambda:shutdown_order.append(('cleanup',None))), \
     patch.object(main.os,'_exit',side_effect=exit_worker):
    try:main.send()
    except WorkerExited:pass
assert shutdown_order==[('cleanup',None),('exit',1)]
print('Token encerrado elimina consultas antes de encerrar o leitor')

for message in (
    'Este evento ao vivo começará em 91 minutos.',
    'O canal não está ao vivo no momento.',
    'Esta transmissão ao vivo foi encerrada.',
    'This live event has ended.',
):
    reply=subprocess.CompletedProcess(['yt-dlp'],1,'',f'ERROR: [youtube] {message}')
    with patch('stream_capture.executar_consulta',return_value=reply):
        assert resolver('https://www.youtube.com/@PalpiteDoPeba/live') is None

reply=subprocess.CompletedProcess(['yt-dlp'],1,'','ERROR: [youtube] Faça login para continuar.')
with patch('stream_capture.executar_consulta',return_value=reply):
    try:
        resolver('https://www.youtube.com/@PalpiteDoPeba/live')
    except ErroCaptura as error:
        assert 'restringiu' in str(error)
    else:
        raise AssertionError('Uma restrição ficou escondida como ausência de live.')
print('Avisos de live em português e inglês classificados sem ocultar restrições')

for status in (403, 429):
    reply = subprocess.CompletedProcess(['yt-dlp'], 1, '', f'Tunnel connection failed: {status} denied')
    with patch('stream_capture.executar_consulta', return_value=reply):
        try:
            resolver('https://www.youtube.com/@PalpiteDoPeba/live')
        except main.ConsultaYouTubeRestrita as error:
            assert str(error) == f'O proxy restringiu a consulta ao YouTube (HTTP {status}).'
        else:
            raise AssertionError('A recusa do túnel precisa ser identificada como falha de acesso.')

# Um recorte largo precisa incluir a última coluna do ano.
import types
def full_header():
    frame=np.zeros((506,900,3),dtype=np.uint8)
    frame[105,390]=255
    def predict(boxes,batch):
        assert len(boxes)==header_count+42 and batch==15
        return [('FEDERAL 20:00 23/12/2026' if box.max() else 'FEDERAL 20:00 23/12/'+incomplete_year,.99)
                for box in boxes[:header_count]]+lines*3
    b=Board.__new__(Board)
    b.predict=predict
    cv=types.SimpleNamespace(INTER_CUBIC=1,resize=lambda image,size,interpolation:image)
    with patch.dict(sys.modules,cv2=cv):
        for incomplete_year in ('20','202'):
            assert len(b.read(frame,fed,None,CHANNELS[5],fed)[0])==7
    wrong=[('FEDERAL 20:00 23/12/2026',.99),('FEDERAL 20:00 23/12/2025',.99)]+[('',0)]*(header_count-2)
    wrong[-1]=('FEDERAL 20:00 23/12/2026',.99)
    assert not Board.sixth(wrong+lines*3,fed)[0]
full_header()
print('Data inteira no sexto canal e rejeição de ano conflitante OK')

from urllib.error import HTTPError
import selecionar_area


def selecionar_quadro_do_canal():
    anterior = [.12345678901234567, .1, .7, .8]
    estado = {"Settings": {"Channel": CHANNELS[0], "Running": True, "Port": 4457, "Crop": anterior},
              "Status": {"reader": CHANNELS[0]}, "CaptureID": "captura-atual", "PreviewID": "previa-atual"}
    with patch.object(selecionar_area.http, 'open', return_value=BytesIO(json.dumps(estado).encode())):
        captura = selecionar_area.captura_central()
    assert captura == ('captura-atual', 'previa-atual', anterior)
    quadro = np.zeros((10, 16, 3), dtype=np.uint8)
    cv = types.SimpleNamespace(IMREAD_COLOR=1, imdecode=lambda dados, modo: quadro)
    with patch.dict(sys.modules, cv2=cv), patch.object(selecionar_area.http, 'open', return_value=BytesIO()) as ler:
        assert selecionar_area.quadro_central(captura) is quadro
        assert ler.call_args.args[0].endswith('/frame.jpg?captura=captura-atual&previa=previa-atual')
    area = [.1, .2, .6, .7]
    with patch.object(selecionar_area.http, 'open', return_value=BytesIO()) as enviar:
        selecionar_area.aplicar_recorte(captura, area)
        req = enviar.call_args.args[0]
    assert req.full_url.endswith('/api/action') and req.get_header('Origin') == selecionar_area.CENTRAL
    assert json.loads(req.data) == {"Op": "crop", "CaptureID": captura[0], "PreviewID": captura[1],
                                   "ExpectedCrop": anterior, "Settings": {"Crop": area}}
    for mensagem in ('Canal alterado.', 'O recorte mudou em outra janela.'):
        erro = HTTPError(req.full_url, 409, mensagem, {}, BytesIO(mensagem.encode()))
        with patch.object(selecionar_area.http, 'open', side_effect=erro):
            try:
                selecionar_area.aplicar_recorte(captura, area)
            except ValueError as ex:
                assert str(ex) == mensagem
            else:
                raise AssertionError('Recorte antigo aceito')
    estado['Status']['reader'] = CHANNELS[1]
    with patch.object(selecionar_area.http, 'open', return_value=BytesIO(json.dumps(estado).encode())):
        try:
            selecionar_area.captura_central()
        except ValueError as ex:
            assert 'preferencial' in str(ex)
        else:
            raise AssertionError('Recorte sobre canal alternativo aceito')


selecionar_quadro_do_canal()
print('Seletor protege o recorte contra troca de canal e edição em outra janela e preserva os ajustes do OBS')


def placar_generico():
    from detector import Deteccao

    reader = CHANNELS[0]
    snapshot = {'day': day, 'captureID': 'placar-ensaio',
                'prefs': {'Running': True, 'Voice': True, 'Channel': reader}}
    start = time.monotonic()
    voice_ready = threading.Event()
    sent = []

    def feed(media, video, audio, end, *, finished, **kwargs):
        assert voice_ready.wait(2)
        for pts in (0, .80, 1.60):
            video.put((None, pts, start + pts), timeout=2)
        finished.set()

    def speak(audio, words, end, **kwargs):
        words.put(({'42'}, 0))
        voice_ready.set()

    def report(key, value, **kwargs):
        if key == 'ocr' and 'Last' in kwargs:
            sent.append(kwargs['Last'])

    detections = [Deteccao('0042', 'ocr', 0, 0, .80),
                  Deteccao('2 x 1', 'ocr', .80, .80, .99),
                  Deteccao('2 x 1', 'ocr', 1.60, 1.60, .99)]
    with patch.object(main.config, 'MODO_PLACAR', True), \
         patch.object(main, 'state', snapshot), patch.object(main, 'placar', ''), \
         patch.object(main, 'feed', feed), patch.object(main, 'speak', speak), \
         patch.object(main, 'report', report), patch.object(main, 'save_preview'), \
         patch('detector.LeitorOCR') as ocr:
        ocr.return_value.ler.side_effect = [[d] for d in detections]
        main.monitor(None, reader, None, reader, capture_id='placar-ensaio')
        assert ocr.return_value.ler.call_count == 3
    assert sent == ['0042', '2 x 1']


placar_generico()
print('Placar genérico confirma imagem com voz e OCR de alta confiança, sem repetir o envio')


def live_video_priority():
    from stream_capture import TempoConsultaYouTube
    class EndTest(BaseException):pass
    reader=CHANNELS[0]
    slot=dict(lk,Source='Canal · '+reader,Video='AbC_0123-xY')
    direct='https://www.youtube.com/watch?v='+slot['Video']
    snapshot={'day':slot['Day'],'focus':slot,'slots':[slot],'results':[],
              'prefs':{'Running':True,'Channel':reader}}
    for failure in (False,True):
        attempts=[]
        def resolve(address,*,parada):
            attempts.append(address)
            if address==direct and failure:raise TempoConsultaYouTube('vídeo demorou')
            return Midia(slot['Video'],(),title='LOOK 21:20 26/12/26')
        def start(media,*args,**kwargs):
            assert media.announced!=failure
            raise EndTest
        with patch.object(main,'state',snapshot),patch.object(main,'ordered',return_value=[reader]), \
             patch.object(main,'resolver',resolve),patch.object(main,'monitor',start):
            try:main.live()
            except EndTest:pass
        assert attempts==[direct]+(['https://www.youtube.com/'+reader+'/live'] if failure else [])


live_video_priority()
print('Vídeo da dupla tem prioridade e /live assume depois de um timeout')


def testar_prioridade_da_live():
    import channel as catalogos
    import subprocess
    from unittest.mock import Mock
    from types import SimpleNamespace
    # Exemplo de duas origens anunciadas que ficariam no fim da fila normal.
    preferred=CHANNELS[0]
    item=dict(lk,Name='COR',Source='Canal · '+CHANNELS[4],Video='C0r_1234xyZ')
    pair=dict(lk,Source='Canal · '+CHANNELS[5],Video='L0k_1234xyZ')
    snapshot={'day':lk['Day'],'focus':item,'pair':pair,'slots':[item,pair],'results':[],
              'prefs':{'Running':True,'Channel':preferred,'Crop':None},'captureID':'atual','stage':'Preparação'}
    enabled=[c for c in CHANNELS if c!=CHANNELS[2]]
    assert main.live_order(preferred,snapshot)==[preferred,CHANNELS[4],CHANNELS[5],CHANNELS[1],CHANNELS[3]]
    assert main.live_order(CHANNELS[4],snapshot)==[CHANNELS[4],CHANNELS[5],*enabled[:3]]
    assert main.live_order(preferred,dict(snapshot,focus=dict(item,Video=''),pair=dict(pair,Day='2000-01-01')))==enabled
    assert main.live_order(CHANNELS[2],snapshot)[0]==CHANNELS[2]
    other=dict(item,Source='Canal · '+CHANNELS[2])
    assert CHANNELS[2] not in main.live_order(preferred,dict(snapshot,focus=other))
    with patch.object(catalogos,'os',SimpleNamespace(name='nt')), \
         patch.object(subprocess,'CREATE_NO_WINDOW',0x08000000,create=True), \
         patch.object(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0x4000,create=True):
        assert catalogos.background_flags()==0x08004000
    with patch.object(main,'state',snapshot),patch.object(main,'active',threading.Event()):
        def stop():return main.ArchiveStop(preferred,'atual',lk['Day'])
        interrupted=stop()
        assert interrupted.is_set()
        snapshot['stage']='Apuração'
        assert stop().is_set()
        snapshot['stage']='Espera'
        assert interrupted.is_set() and not stop().is_set()
        main.active.set()
        assert stop().is_set()
        main.active.clear()
        assert not stop().is_set()
        snapshot['captureID']='troca'
        assert stop().is_set()
        snapshot['captureID']='atual'
        def read(*args):
            main.active.set()
            return [({1:('0194',.999)},'COR')]
        reader=Mock()
        reader.read_all.side_effect=read
        with patch.object(main,'board',reader,create=True),patch.object(main,'publish') as publish:
            current=stop()
            main.recover_recording(preferred,item,CHANNELS[4],[1,2],capture_id='atual',stop=current)
            assert current.is_set() and reader.read_all.call_count==1 and not publish.called


def testar_retomada_do_mesmo_video():
    class EndTest(BaseException):
        pass

    preferred,backup,felicidade,jb=CHANNELS[5],CHANNELS[1],CHANNELS[2],CHANNELS[4]
    rio=dict(lk,Name='COR',Time='21:30',Video='',Source='Canal · '+jb)
    look=dict(lk,Time='21:30',Video='')
    id_jb='JB_0123-xyz'
    id_backup='PE_0123-xyz'
    direct='https://www.youtube.com/watch?v='+id_jb
    title='Corujinha 21h30 26/12/2026'

    for action in ('retomou','encerrou','segunda queda','novo motor','rodada concluída','fim após conclusão'):
        queries=[]
        played=[]
        completed=action in ('rodada concluída','fim após conclusão')
        ended=False
        snapshot=dict(
            day=lk['Day'], slots=[rio,look], focus=rio, pair=look,
            results=[dict(rio,Prize=i) for i in range(1,8)], captureID='sessao',
            prefs={'Running':True,'Channel':preferred},
        )
        if action=='novo motor':
            snapshot['resumeLive']={'Video':id_jb,'Reader':jb,'Day':lk['Day']}
        if completed:
            snapshot['results'].extend(dict(look,Prize=i) for i in range(1,8))

        def resolve(address,*,parada,confirmar_fim=False):
            nonlocal ended
            queries.append(address)
            if completed and played and not ended and not confirmar_fim:
                raise EndTest
            if address==direct:
                from stream_capture import TempoConsultaYouTube
                assert confirmar_fim
                if action=='rodada concluída' and queries.count(direct)==1:
                    raise TempoConsultaYouTube
                if action in ('encerrou','fim após conclusão') or action=='segunda queda' and queries.count(direct)==3:
                    ended=True
                    raise TransmissaoEncerrada
                if action=='segunda queda' and queries.count(direct)==2:
                    return None
                return Midia(id_jb,(),title=title)
            if jb in address and not played:
                return Midia(id_jb,(),title=title)
            if (backup in address or felicidade in address) and direct in queries:
                return Midia(id_backup,(),title='LOOK 21:20 26/12/2026')

        def play(media,channel,slot,reader,*args,**kwargs):
            played.append((media.id,reader))
            if media.id==id_backup or action=='novo motor' or (len(played)==2 and action in ('retomou','rodada concluída')):
                raise EndTest

        with TemporaryDirectory() as profile,patch.object(main.config,'PASTA',Path(profile)/'motor'), \
             patch.object(main,'state',snapshot),patch.object(main,'resolver',resolve), \
             patch.object(main,'monitor',play),patch.object(main,'report',return_value=True), \
             patch.object(main.config,'INTERVALO_LIVE',0):
            try:
                main.live()
            except EndTest:
                pass
            assert (Path(profile)/'lives-encerradas.json').exists()==ended
        attempts={'segunda queda':3,'rodada concluída':2}
        assert queries.count(direct)==attempts.get(action,1),queries
        assert all(felicidade not in address for address in queries),queries
        expected=[(id_jb,jb)]
        if action=='novo motor':assert queries==[direct],queries
        if action in ('retomou','segunda queda','rodada concluída'):expected.append((id_jb,jb))
        if action in ('encerrou','segunda queda','fim após conclusão'):expected.append((id_backup,backup))
        assert played==expected,(action,played)


def testar_live_encerrada_nao_volta():
    from types import SimpleNamespace
    from stream_capture import url_do_video

    class EndTest(BaseException):pass

    reader=CHANNELS[0]
    old_id,new_id='AbC_0123-xY','AbC_0123-xZ'
    old=dict(lk,Video=old_id,Source='Canal · '+reader)
    new=dict(old,Video=new_id,Name='LOOK 23',Time='23:20')
    snapshot=dict(day=old['Day'],slots=[old],focus=old,results=[],captureID='sessao',
                  prefs={'Running':True,'Channel':reader})
    route='https://www.youtube.com/'+reader+'/live'
    direct=url_do_video(old_id)
    queries,played=[],[]
    clock=SimpleNamespace(now=0)
    clock.monotonic=lambda:clock.now
    clock.time=lambda:main.slot_time(old)

    def advance(seconds):
        clock.now+=seconds
        if clock.now>=80:snapshot['slots']=[old,new]
        if clock.now>=120:raise EndTest
    clock.sleep=advance

    def resolve(address,*,parada,confirmar_fim=False):
        queries.append((address,confirmar_fim,clock.now))
        if address==direct and confirmar_fim:
            raise TransmissaoEncerrada
        if address in (direct,route):return Midia(old_id,(),title='LOOK 21:20 26/12/26')
        if address==url_do_video(new_id):return Midia(new_id,(),title='LOOK 23:20 26/12/26')

    def play(media,*args,**kwargs):
        played.append(media.id)
        if media.id==new_id or len(played)>1:raise EndTest

    with TemporaryDirectory() as profile,patch.object(main.config,'PASTA',Path(profile)/'motor'), \
         patch.object(main,'state',snapshot),patch.object(main,'time',clock), \
         patch.object(main,'ordered',return_value=[reader]),patch.object(main,'resolver',resolve), \
         patch.object(main,'monitor',play),patch.object(main,'report',return_value=True), \
         patch.object(main.config,'INTERVALO_LIVE',15),patch.object(main,'live_catalog'):
        main.live_catalog=((reader,old['Day'],'sessao'),{reader:(330,(old_id,))})
        try:main.live()
        except EndTest:pass
        assert played==[old_id,new_id],(played,queries)
        assert [(address,ending) for address,ending,_ in queries if address==direct]==[(direct,False),(direct,True)]
        ended_at=next(at for address,ending,at in queries if address==direct and ending)
        assert any(address==route and at>ended_at+60 for address,_,at in queries),queries
        assert json.loads((Path(profile)/'lives-encerradas.json').read_text(encoding='utf-8'))==[old_id]

        queries.clear()
        played.clear()
        snapshot.update(captureID='reaberta',resumeLive={'Day':old['Day'],'Reader':reader,'Video':old_id})
        main.live_catalog=((reader,old['Day'],'reaberta'),{reader:(330,(old_id,))})
        try:main.live()
        except EndTest:pass
        assert played==[new_id] and all(address!=direct for address,_,_ in queries),(played,queries)


def testar_repeticao_de_segmento_hls():
    from types import SimpleNamespace
    import stream_capture
    hls=Midia('JB_0123-xyz',(stream_capture.Entrada('https://example.com/live.m3u8',protocolo='m3u8_native'),))
    direto=Midia(hls.id,(stream_capture.Entrada('https://example.com/live.mp4'),))
    for ajuda,suportado in [('  -seg_max_retry <int> D',True),('  -live_start_index <int> D',False)]:
        stream_capture.suporta_repetir_segmento.cache_clear()
        resposta=SimpleNamespace(returncode=0,stdout=ajuda)
        with patch.object(stream_capture,'executar_consulta',return_value=resposta) as consulta:
            for previa in (False,True):
                cmd=stream_capture.comando_ffmpeg(hls,previa_hls=previa)
                assert ('-seg_max_retry' in cmd)==suportado
                if suportado:
                    assert cmd[cmd.index('-seg_max_retry')+1]=='1'
            assert '-seg_max_retry' not in stream_capture.comando_ffmpeg(direto)
            consulta.assert_called_once()
    stream_capture.suporta_repetir_segmento.cache_clear()


def testar_partida_do_motor():
    events=[]
    recovery_waits=[]
    snapshot={'prefs':{'Voice':True},'day':lk['Day']}
    class Model:
        tesseract='tesseract'
        def __init__(self):events.append('OCR')
    class Thread:
        def __init__(self,*,target,args=(),**kwargs):
            self.name=target.__name__
            if self.name=='recover':recovery_waits.append(args[0])
        def start(self):events.append(self.name)
    def report(key,value):events.append(key+'/'+value)
    def start_live(espera):
        assert recovery_waits==[espera]
        events.append('live')
    with patch.object(main,'send',return_value=snapshot),patch.object(main,'url','http://127.0.0.1:18863',create=True), \
         patch.object(main,'report',report),patch.object(main,'status',report),patch.object(main,'Board',Model), \
         patch.object(main,'preparar_voz',lambda:events.append('DLL')),patch.object(main,'state',{}), \
         patch.object(main,'board',None,create=True),patch.object(main.threading,'Thread',Thread), \
         patch.object(main,'live',start_live),patch.object(main.config,'MODO_PLACAR',False):
        main.run()
    assert events.index('control_obs')<events.index('DLL')<events.index('OCR')<events.index('engine/Pronto')
    assert events.count('portal_monitor')==2 and events.index('portal_monitor')<events.index('OCR')
    for work in ('refresh','monitor_ranking','recover','monitor','live'):
        assert events.index(work)>events.index('engine/Pronto'),events


testar_prioridade_da_live()
testar_retomada_do_mesmo_video()
testar_live_encerrada_nao_volta()
testar_repeticao_de_segmento_hls()
testar_partida_do_motor()
print('Programa e portais disponíveis na abertura. Prioridade ao modelo, vídeos da dupla e live em preparação.')


def testar_retomada_da_gravacao():
    from unittest.mock import Mock
    class EndTest(BaseException):pass
    channel=CHANNELS[1]
    item=dict(lk,Source='Canal · '+channel,Video='Teste000001')
    snapshot={'day':item['Day'],'slots':[item],'results':[],'captureID':'id',
              'prefs':{'Running':True,'Channel':channel,'Crop':None},'stage':'Espera'}
    events=[]
    def get_frames(video,parts,*,parada):
        assert video==item['Video']
        if not events:
            snapshot['stage']='Preparação'
            assert parada.is_set()
            events.append('interrompida')
            return
        assert not parada.is_set() and snapshot['stage']=='Espera'
        events.append('retomada')
        yield 'quadro'
    def pause(_):
        assert events==['interrompida']
        snapshot['stage']='Espera'
    queue_mock=Mock()
    queue_mock.get.side_effect=[(channel,'id',item),EndTest()]
    model=Mock()
    model.read_all.return_value=[({1:('0194',.99)},'LOOK')]
    with patch.object(main,'state',snapshot),patch.object(main,'historical',queue_mock), \
         patch.object(main,'board',model,create=True),patch.object(main,'archived_frame',get_frames), \
         patch.object(main,'active',threading.Event()),patch.object(main.time,'sleep',pause), \
         patch.object(main.time,'time',return_value=main.slot_time(item)+1800), \
         patch.object(main,'capture_status') as notify, patch.object(main,'store',return_value=True) as publish:
        try:main.recover()
        except EndTest:pass
    assert events==['interrompida','retomada']
    assert publish.call_count==1 and publish.call_args.args[4]=='Arquivo do canal'
    assert any(c.args[2]=='ocrCheck' and c.args[3].startswith('Gravação · ') for c in notify.call_args_list)


testar_retomada_da_gravacao()
print('Gravação interrompida na preparação volta à fila sozinha e mantém sua origem.')


def testar_agenda_leve_durante_live():
    from unittest.mock import Mock
    import channel
    current=dict(day=day,slots=[],prefs={'Running':True,'Channel':CHANNELS[0]})
    calls=[]
    def listing(name, *, parada, max_entries):
        calls.append((name,max_entries))
        return []
    def notify(*args, **kwargs):
        return {'slots':[]}
    with patch.object(main,'state',current),patch.object(main,'watching',return_value=True), \
         patch.object(main,'capture_status',side_effect=notify), \
         patch.object(main,'catalog',side_effect=listing), \
         patch.object(main,'active',threading.Event()):
        assert main.refresh_catalogs(CHANNELS[0],day,'capture')==300
        assert len(calls)==6 and all(limit==45 for _,limit in calls)
        calls.clear()
        main.active.set()
        assert main.refresh_catalogs(CHANNELS[0],day,'capture')==300
        assert len(calls)==6 and all(limit==12 for _,limit in calls)
    result=Mock(returncode=0,stdout='{"entries":[]}')
    with patch('stream_capture.executar_consulta',return_value=result) as query:
        assert channel.catalog(CHANNELS[0],max_entries=12)==[]
    argv=query.call_args.args[0]
    assert argv[argv.index('--playlist-end')+1]=='12'


testar_agenda_leve_durante_live()
print('Agenda consulta os seis canais com lista curta durante a live.')


def testar_recuperacao_no_canal_da_captura():
    """O canal em uso pode diferir da preferência. Nunca inferir fim pelo timeout."""
    from copy import deepcopy
    from types import SimpleNamespace
    from stream_capture import TempoConsultaYouTube, url_do_video
    class EndTest(BaseException):
        pass

    preferred,reader=CHANNELS[5],CHANNELS[4]
    current,upcoming='JB_0123-xyz','JB_4567-xyz'
    saved=dict(Video=current,Reader=reader,Day=day)
    direct=url_do_video(current)
    route='https://www.youtube.com/'+reader+'/live'
    announced=url_do_video(upcoming)
    slot=dict(Day=day,Name='COR',Time='21:30',Video=upcoming,Source='Canal · '+reader)
    old=Midia(current,(),title='PTN 18:20 23/12/2026')
    new=Midia(upcoming,(),title='COR 21:30 23/12/2026')
    for case in ('mesmo vídeo','dupla incompleta','dupla concluída','anúncio','revisão','genérico'):
        done=case in ('dupla concluída','anúncio','revisão','genérico')
        snapshot=dict(day=day,slots=[slot],captureID='cap',focus=None,pair=None,
                      prefs=dict(Running=True,Channel=preferred),results=[],
                      completedLive=saved if done else None,resumeLive=None if done else saved)
        original=deepcopy(snapshot)
        queries=[]
        played=[]
        clock=SimpleNamespace(now=0,time=main.time.time)
        def advance(seconds):
            clock.now+=seconds
            if clock.now>65:raise EndTest
        clock.sleep=advance
        clock.monotonic=lambda:clock.now

        def resolve(address,*,parada,confirmar_fim=False):
            queries.append((address,confirmar_fim))
            if len(queries)>10:raise EndTest
            if address==direct:raise TempoConsultaYouTube()
            if address==route:
                if case=='mesmo vídeo':return old
                if case=='anúncio':return None
                if case=='revisão':
                    snapshot.update(completedLive=None,resumeLive=saved)
                if case=='genérico':return Midia(upcoming,(),title='Ao vivo')
                return new
            if address==announced and case=='anúncio':return new

        def play(media,channel,slot,source,*args,**kwargs):
            played.append((media.id,channel,source))
            raise EndTest

        with patch.object(main,'state',snapshot), patch.object(main,'resolver',resolve), \
             patch.object(main,'monitor',play), patch.object(main,'report',return_value=True), \
             patch.object(main.log,'warning'), patch.object(main,'time',clock):
            try:main.live()
            except EndTest:pass
        addresses={url for url,_ in queries}
        assert queries[0]==(direct,True) and route in addresses,(case,queries)
        assert addresses<={direct,route,announced} and all(end==(url==direct) for url,end in queries),queries
        expected={'mesmo vídeo':current,'dupla concluída':upcoming,'anúncio':upcoming}.get(case)
        assert played==([(expected,preferred,reader)] if expected else []),(case,played)
        if not done:assert announced not in addresses,queries
        if case=='anúncio':assert announced in addresses
        for field in ('prefs','slots','results'):assert snapshot[field]==original[field]


testar_recuperacao_no_canal_da_captura()
print('A queda preserva o vídeo da dupla incompleta e a preferência. A dupla concluída libera a próxima live do mesmo canal.')


def testar_recusa_na_entrega_do_video():
    from av import VideoFrame
    from stream_capture import Entrada, EntregaVideoRestrita, capturar

    media = Midia('JB_0123-xyz', (Entrada('http://127.0.0.1/placar.ts'),))
    for status in (403, 429):
        command = [sys.executable, '-c', 'import sys; sys.stderr.write(sys.argv[1]); sys.exit(1)',
                   f'HTTP error {status} em http://127.0.0.1/placar.ts?assinatura=teste']
        with patch('stream_capture.comando_ffmpeg', return_value=command):
            try:
                list(capturar(media, threading.Event(), com_audio=False))
            except EntregaVideoRestrita as error:
                assert str(error) == f'A entrega do vídeo respondeu HTTP {status}.'
            else:
                raise AssertionError('O FFmpeg perdeu a recusa de acesso.')

    events = []
    with patch.object(main, 'capturar', side_effect=EntregaVideoRestrita('HTTP 403')) as capture:
        main.feed_local(media, queue.Queue(), queue.Queue(), threading.Event(),
                        notify=lambda *item: events.append(item))
        assert capture.call_count == 1
    assert events == [('videoRestricted', 'HTTP 403')]

    # Com faixas separadas, a recusa na primeira tentativa ainda permite ler só o vídeo.
    split = Midia(media.id, media.entradas + (Entrada('http://127.0.0.1/voz'),))
    frames = queue.Queue()
    events.clear()
    with patch.object(main, 'capturar', side_effect=[EntregaVideoRestrita('HTTP 403'), [VideoFrame(4, 4)]]):
        main.feed_local(split, frames, queue.Queue(), threading.Event(),
                        notify=lambda *item: events.append(item))
    assert frames.qsize() == 1
    assert events == [('voice', 'Áudio indisponível · leitura pela imagem')]


testar_recusa_na_entrega_do_video()
print('FFmpeg distingue recusas na entrega e mantém o endereço fora do diagnóstico.')


def testar_cadencia_consulta_restrita():
    from copy import deepcopy
    from types import SimpleNamespace
    from stream_capture import EntregaVideoRestrita, url_do_video

    class EndTest(BaseException):
        pass

    preferred, reader = CHANNELS[5], CHANNELS[4]
    video_id = 'JB_0123-xyz'
    slot = dict(Day=day, Name='PTN', Time='18:20', Video=video_id, Source='Canal · '+reader)
    live = dict(Day=day, Reader=reader, Video=video_id)
    payload = json.dumps(dict(live_status='is_live', id=video_id,
                              title='PTN 18:20 23/12/2026', url='http://127.0.0.1/test.ts'))
    for failure, times in (('consulta',[0,15,45,105,165]), ('entrega',[0,15,45,105,165,180]),
                           ('tempo',[0,5,10,15,20])):
        snapshot = dict(day=day, slots=[slot], captureID='cap', focus=slot, pair=None, results=[],
                        prefs=dict(Running=True, Channel=preferred), resumeLive=live)
        original = deepcopy(snapshot)
        queries, reports, played = [], [], []
        clock = SimpleNamespace(now=0, time=time.time)
        clock.monotonic = lambda: clock.now

        def advance(seconds):
            clock.now += seconds
            if clock.now > max(times)+5:
                raise EndTest

        clock.sleep = advance

        def query(command, **_):
            queries.append((clock.now, command[-1]))
            if failure == 'entrega' or len(queries) > 4:
                return subprocess.CompletedProcess(command, 0, payload, '')
            if failure == 'consulta':
                return subprocess.CompletedProcess(command, 1, '', 'ERROR: HTTP Error 403: Forbidden')
            raise subprocess.TimeoutExpired(command, 22)

        def report(key, label, **data):
            if key == 'youtube':
                reports.append((label,data))
            return True

        def play(media, channel, item, actual, *_args, **options):
            played.append((media.id, channel, actual, item['Time']))
            if failure == 'entrega':
                if len(played) <= 4:
                    raise EntregaVideoRestrita('A entrega do vídeo respondeu HTTP 403.')
                if len(played) == 5:
                    options['on_first_frame']()
                    raise EntregaVideoRestrita('Outra recusa após um quadro recebido.')
            raise EndTest

        with patch.object(main,'state',snapshot), patch.object(main,'report',report), \
             patch.object(main,'monitor',play), patch.object(main,'time',clock), \
             patch.object(main.config,'INTERVALO_LIVE',15), patch.object(main.config,'MODO_PLACAR',False), \
             patch('stream_capture.executar_consulta',query), patch.object(main.log,'warning'):
            try:
                main.live()
            except EndTest:
                pass
        assert [t for t,_ in queries]==times,(failure,queries)
        assert {address for _,address in queries}=={url_do_video(video_id),'https://www.youtube.com/'+reader+'/live'}
        if failure == 'tempo':
            expected = ['Reconectando ao mesmo vídeo'] * 4
        else:
            stage = 'Consulta ao YouTube restrita' if failure == 'consulta' else 'Entrega de vídeo recusada'
            delays = (15,30,60,60,15) if failure == 'entrega' else (15,30,60,60)
            expected = [f'{stage} · próxima tentativa em {delay} s' for delay in delays]
        assert [label for label,_ in reports]==expected,reports
        assert all((a['Channel'],a['Reader'],a['LiveVideo'])==(preferred,reader,video_id)
                   and not a.get('ReleaseLive') for _,a in reports)
        assert played==[(video_id,preferred,reader,slot['Time'])] * (6 if failure == 'entrega' else 1)
        assert snapshot==original


testar_cadencia_consulta_restrita()
print('Restrições na consulta ou na entrega têm avisos distintos e pausa progressiva. Timeout mantém a retomada rápida.')


def testar_restricao_na_busca_inicial():
    from copy import deepcopy
    from types import SimpleNamespace

    class EndTest(BaseException):
        pass

    preferred, alternate = CHANNELS[0], CHANNELS[1]
    video = 'PT_0123-xyz'
    payload = json.dumps(dict(live_status='is_live', id=video,
                              title='PT 14:20 23/12/2026', url='http://127.0.0.1/test.ts'))
    for other_available in (False, True):
        readers = [preferred, alternate] if other_available else [preferred]
        chosen = alternate if other_available else preferred
        slot = dict(Day=day, Name='PT', Time='14:20', Video='', Source='Canal · '+chosen)
        snapshot = dict(day=day, slots=[slot], captureID='cap', focus=slot, pair=None,
                        results=[], prefs=dict(Running=True, Channel=preferred))
        original = deepcopy(snapshot)
        queries = {c: [] for c in readers}
        reports, played = [], []
        clock = SimpleNamespace(now=0, time=time.time)
        clock.monotonic = lambda: clock.now

        def advance(seconds):
            clock.now += seconds
            if clock.now > 120:
                raise EndTest

        clock.sleep = advance

        def query(command, **_):
            channel = command[-1].split('/')[-2]
            calls = queries[channel]
            calls.append(clock.now)
            if channel==chosen and len(calls)>(2 if other_available else 3):
                return subprocess.CompletedProcess(command,0,payload,'')
            error = ('ERROR: HTTP Error 403: Forbidden' if len(calls)==1
                     else 'ERROR: HTTP Error 429: Too Many Requests') if channel==preferred else 'ERROR: Not currently live'
            return subprocess.CompletedProcess(command,1,'',error)

        def report(key,label,**data):
            if key=='youtube':reports.append((label,data))
            return True

        def play(media,channel,item,reader,*_args,**_kwargs):
            played.append((media.id,channel,reader,item['Time']))
            raise EndTest

        with patch.object(main,'state',snapshot), patch.object(main,'report',report), \
             patch.object(main,'monitor',play), patch.object(main,'time',clock), \
             patch.object(main,'live_order',return_value=readers), patch.object(main.log,'warning'), \
             patch.object(main.config,'INTERVALO_LIVE',15), patch.object(main.config,'MODO_PLACAR',False), \
             patch('stream_capture.executar_consulta',query):
            try:
                main.live()
            except EndTest:
                pass
        assert queries[preferred]==([0,15] if other_available else [0,15,45,105]),queries
        if other_available:
            assert queries[alternate]==[0,15,30],queries
        assert reports and all(label.startswith('Consulta ao YouTube restrita') for label,_ in reports),reports
        assert played==[(video,preferred,chosen,slot['Time'])]
        assert snapshot==original


testar_restricao_na_busca_inicial()
print('Busca inicial distingue 403 e 429, espaça as consultas recusadas e mantém outro canal disponível.')


def testar_retomada_depois_da_verificacao():
    from copy import deepcopy
    from types import SimpleNamespace
    from stream_capture import url_do_video

    class EndTest(BaseException):
        pass

    reader = CHANNELS[5]
    video = 'PTN0123-xyz'
    slot = dict(Day=day, Name='PTN', Time='18:20', Video=video, Source='Canal · '+reader)
    snapshot = dict(day=day, slots=[slot], captureID='cap-verificacao', focus=None, pair=None,
                    results=[], prefs=dict(Running=True, Channel=reader))
    original = deepcopy(snapshot)
    watch = url_do_video(video)
    channel = 'https://www.youtube.com/'+reader+'/live'
    payload = json.dumps(dict(live_status='is_live', id=video,
                              title='PTN 18:20 23/12/2026', url='http://127.0.0.1/test.ts'))
    calls, labels, played = [], [], []
    clock = SimpleNamespace(now=0, time=time.time)
    clock.monotonic = lambda: clock.now

    def advance(seconds):
        clock.now += seconds
        if clock.now > 75:
            raise EndTest

    clock.sleep = advance

    def query(command, **_):
        address = command[-1]
        calls.append((clock.now,address))
        if address == channel:
            return subprocess.CompletedProcess(command, 1, '', 'ERROR: Not currently live')
        assert address == watch
        if sum(a == watch for _,a in calls) < 3:
            return subprocess.CompletedProcess(command, 1, '', "ERROR: HTTP Error 403: Sign in to confirm you’re not a bot")
        return subprocess.CompletedProcess(command, 0, payload, '')

    def report(key,label,**data):
        if key == 'youtube':
            labels.append(label)
        return True

    def play(media,preferred,item,actual,*_args,**_options):
        played.append((media.id,preferred,actual,item['Time']))
        raise EndTest

    with patch.object(main,'state',snapshot), patch.object(main,'report',report), \
         patch.object(main,'monitor',play), patch.object(main,'time',clock), \
         patch.object(main,'live_order',return_value=[reader]), patch.object(main,'live_catalog',None), \
         patch.object(main.config,'INTERVALO_LIVE',15), patch.object(main.config,'MODO_PLACAR',False), \
         patch('stream_capture.executar_consulta',query), patch.object(main.log,'warning'):
        try:
            main.live()
        except EndTest:
            pass
    assert calls == [(at,address) for at in (0,15,45) for address in (channel,watch)], calls
    assert labels == [f'Consulta ao YouTube restrita · verificação de acesso · próxima tentativa em {delay} s'
                      for delay in (15,30)], labels
    assert played == [(video,reader,reader,slot['Time'])] and snapshot == original


testar_retomada_depois_da_verificacao()
print('Verificação de acesso respeita a espera mesmo quando o canal responde sem live e retoma o anúncio autorizado.')


def testar_gravacao_aguarda_verificacao():
    import queue
    from types import SimpleNamespace
    from channel import archived_frame
    from stream_capture import VerificacaoYouTubeNecessaria

    reply = subprocess.CompletedProcess(['yt-dlp'],1,'','ERROR: [youtube] Faça login para continuar.')
    with patch('stream_capture.executar_consulta',return_value=reply):
        try:
            list(archived_frame('PTN0123-xyz'))
        except VerificacaoYouTubeNecessaria:
            pass
        else:
            raise AssertionError('O arquivo precisa reconhecer o mesmo pedido de verificação do leitor.')

    class EndTest(BaseException):
        pass

    reader=CHANNELS[5]
    slot=dict(Day=day, Name='PTN', Time='18:20', Video='PTN0123-xyz', Source='Canal · '+reader)
    snapshot=dict(day=day, captureID='cap-arquivo', results=[], stage='Espera',
                  prefs=dict(Running=True,Channel=reader))
    espera=main.EsperaYouTube()
    espera.refused(reader,VerificacaoYouTubeNecessaria('Verificação de acesso'),0)
    clock=SimpleNamespace(now=0)
    clock.monotonic=lambda:clock.now
    received=False

    def next_task(timeout=None):
        nonlocal received
        if not received:
            received=True
            return reader,snapshot['captureID'],slot
        if timeout is None:
            raise EndTest
        clock.now+=timeout
        raise queue.Empty

    attempts=[]

    def read_frames(video,*_args,**_options):
        attempts.append((clock.now,video))
        return []

    with patch.object(main,'state',snapshot), patch.object(main,'time',clock), \
         patch.object(main,'historical',SimpleNamespace(get=next_task)), patch.object(main,'active',threading.Event()), \
         patch.object(main,'archived_frame',read_frames), patch.object(main,'recover_recording',return_value={'PTN':7}), \
         patch.object(main,'capture_status'):
        try:
            main.recover(espera)
        except EndTest:
            pass
    assert attempts==[(15,slot['Video'])], attempts


testar_gravacao_aguarda_verificacao()
print('A conferência de gravações respeita a espera de acesso do leitor.')


def testar_entrada_ao_vivo_do_catalogo():
    from copy import deepcopy
    from types import SimpleNamespace
    from stream_capture import ConsultaYouTubeRestrita, url_do_video

    class EndTest(BaseException):
        pass

    preferred = CHANNELS[1]
    video, upcoming, private = 'PTV0123-xyz', 'ABC0123-xyz', 'DEF0123-xyz'
    previous = 'PTX0123-xyz'
    previous_watch = url_do_video(previous)
    public_watch = url_do_video(video)
    channel_live = 'https://www.youtube.com/'+preferred+'/live'
    slot = dict(Day=day,Name='PTV',Time='16:20',Source='Estimativa · histórico',Video='')
    for case in ('ao vivo','programada','vencida','outro leitor','recusada',
                 'título antigo','título antigo sem catálogo','título futuro','título antigo após conclusão'):
        snapshot = dict(day=day,captureID='cap-atual',slots=[slot],focus=slot,pair=None,results=[],
                        prefs=dict(Channel=preferred,Running=True))
        transition = case=='título antigo após conclusão'
        if transition:snapshot['completedLive']=dict(Day=day,Reader=preferred,Video=previous)
        original = deepcopy(snapshot)
        entries = [dict(id=upcoming,live_status='is_upcoming'),
                   dict(id=private,live_status='is_live',availability='private')]
        if case not in ('programada','título antigo sem catálogo'):
            entries.append(dict(id=video,live_status='is_live',title='Ao vivo'))
        calls, playing, reports = [], [], []
        clock = SimpleNamespace(now=0,time=time.time)
        clock.monotonic = lambda: clock.now

        def end_wait(seconds):
            if not transition or clock.now>=35:raise EndTest
            clock.now+=seconds

        clock.sleep = end_wait

        def listing(reader,*,parada,max_entries):
            return entries if reader==preferred else []

        def status(channel,capture_id,key,label,**data):
            if key=='youtube':reports.append(label)
            return dict(slots=[])

        def resolve(address,*,parada,confirmar_fim=False):
            calls.append(address)
            if transition and address==previous_watch:
                assert confirmar_fim
                return None
            if case=='recusada' or address==channel_live and case=='ao vivo':
                raise ConsultaYouTubeRestrita('Acesso recusado no ensaio.')
            date = {'título antigo':'22/12/2026','título antigo sem catálogo':'22/12/2026',
                    'título antigo após conclusão':'22/12/2026',
                    'título futuro':'24/12/2026'}.get(case,'23/12/2026')
            return Midia(video,(),title='PTV 16:20 '+date)

        def monitor(media,channel,item,reader,*_args,**_kwargs):
            playing.append((media.id,channel,reader,item))
            raise EndTest

        with patch.object(main,'state',snapshot), patch.object(main,'time',clock), \
             patch.object(main,'catalog',side_effect=listing), patch.object(main,'resolver',resolve), \
             patch.object(main,'capture_status',side_effect=status), patch.object(main,'monitor',monitor), \
             patch.object(main,'live_order',return_value=[preferred]), patch.object(main.log,'warning'), \
             patch.object(main,'live_catalog',None,create=True), patch.object(main.config,'MODO_PLACAR',False):
            main.refresh_catalogs(preferred,day,snapshot['captureID'])
            if case=='vencida':clock.now=400
            if case=='outro leitor':snapshot['captureID']='cap-novo'
            try:main.live()
            except EndTest:pass
        expected = public_watch if case in ('ao vivo','recusada','título antigo','título futuro') else channel_live
        if transition:assert calls==[previous_watch,previous_watch,channel_live],calls
        else:assert calls==([expected,channel_live] if case=='título futuro' else [expected]),(case,calls)
        if case in ('recusada','título antigo sem catálogo','título futuro'):
            assert not playing,(case,playing)
        else:
            [(media_id,channel,reader,item)]=playing
            assert (media_id,channel,reader)==(video,preferred,preferred)
            if case=='título antigo' or transition:
                assert item==dict(Day=day,Name='',Video=video,OCRHeader=True,PublicLive=True)
            else:
                assert item['Time']==slot['Time'] and not item.get('OCRHeader')
        if case=='recusada':assert reports[-1].startswith('Consulta ao YouTube restrita'),reports
        assert snapshot['slots']==original['slots'] and snapshot['prefs']==original['prefs']


testar_entrada_ao_vivo_do_catalogo()
print('O leitor reutiliza o vídeo público ao vivo do próprio canal. Agendas expiradas, vídeos privados e recusas são respeitados.')


def testar_validade_do_catalogo_por_canal():
    from types import SimpleNamespace
    from subprocess import TimeoutExpired

    preferred, other = CHANNELS[:2]
    video, other_video = 'PTV0123-xyz', 'PTV0123-abc'
    snapshot = dict(day=day, captureID='cap', results=[], prefs=dict(Channel=preferred, Running=True))
    clock = SimpleNamespace(now=10)
    clock.monotonic = lambda:clock.now
    listings = {preferred:[dict(id=video,live_status='is_live')],
                other:[dict(id=other_video,live_status='is_live')]}

    def listing(reader,**_):
        entries = listings.get(reader,[])
        if entries is None:
            raise TimeoutExpired('catálogo',40)
        return entries

    def current(reader):
        return main.catalog_live_video(reader,snapshot,set(),set(),clock.now)

    def report(_channel,_capture,key,_label,**_):
        if key=='channel'+str(CHANNELS.index(preferred)) and clock.now==10:
            assert current(preferred)==video, 'O leitor deve receber a live antes de terminar toda a agenda.'
        return dict(slots=[])

    with patch.object(main,'state',snapshot), patch.object(main,'time',clock), \
         patch.object(main,'live_catalog',None), patch.object(main,'catalog',side_effect=listing), \
         patch.object(main,'capture_status',side_effect=report), patch.object(main.log,'warning'):
        main.refresh_catalogs(preferred,day,'cap')
        assert current(preferred)==video and current(other)==other_video
        clock.now=60
        listings[preferred]=None
        main.refresh_catalogs(preferred,day,'cap')
        assert current(preferred)==video and current(other)==other_video
        clock.now=10+main.VALIDADE_LIVES_CATALOGO
        assert current(preferred) is None and current(other)==other_video
        listings[preferred]=[dict(id=video,live_status='is_live')]
        main.refresh_catalogs(preferred,day,'cap')
        assert current(preferred)==video
        listings[preferred]=[]
        main.refresh_catalogs(preferred,day,'cap')
        assert current(preferred) is None


testar_validade_do_catalogo_por_canal()
print('O catálogo avisa o leitor por canal, conserva a última resposta recente durante falhas e expira sem renová-la.')


def testar_chrome_apos_verificacao():
    from types import SimpleNamespace
    from stream_capture import ConsultaYouTubeRestrita, TempoConsultaYouTube, VerificacaoYouTubeNecessaria, url_do_video

    class EndTest(BaseException):
        pass

    preferred, reserve = CHANNELS[:2]
    video = 'JB_0123-xyz'
    watch = url_do_video(video)
    slot = dict(Day=day, Name='PTN', Time='18:20', Source='Canal · '+preferred, Video=video)
    clock = SimpleNamespace(time=lambda:main.slot_time(slot), monotonic=lambda:10)

    def finish(*_):
        raise EndTest

    clock.sleep = finish
    for case, expected in (('anúncio', True), ('catálogo', True), ('catálogo recente', True),
                           ('fora da agenda', True), ('normal', False), ('sem autorização', None),
                           ('outro canal', None), ('outra recusa', None), ('vídeo desconhecido', None),
                           ('vídeo privado', None), ('duas lives', None), ('prazo no vídeo', True),
                           ('prazo no canal', True), ('prazo só com anúncio', None),
                           ('prazo com catálogo expirado', None), ('prazo sem autorização', None)):
        reader = reserve if case=='outro canal' else preferred
        announced = case in ('anúncio','normal','sem autorização','outro canal','outra recusa','prazo só com anúncio')
        snapshot = dict(day=day, captureID='cap', slots=[slot] if announced else [],
                        focus=slot if announced else None, pair=None, results=[], stage='Espera',
                        prefs=dict(Channel=preferred, Running=True, BrowserPlayback=not case.endswith('sem autorização')))
        if case=='catálogo recente':
            snapshot['stage']='Preparação'
        expiry = 10 if case=='prazo com catálogo expirado' else 100
        cache = (preferred,day,'cap'),{reader:(expiry,(video,))}
        catalog = cache if case in ('catálogo','outro canal','prazo no vídeo','prazo com catálogo expirado',
                                    'prazo sem autorização') else None
        entries = [dict(id='PTN0123-abc',live_status='is_upcoming')]
        if case in ('catálogo recente','fora da agenda','vídeo privado','duas lives'):
            entries.append(dict(id=video,live_status='is_live',
                                availability='private' if case=='vídeo privado' else 'public'))
        if case=='duas lives':
            entries.append(dict(id='PTN0123-def',live_status='is_live',availability='public'))
        calls, played = [], []

        def resolve(address, **_):
            calls.append(address)
            if case.startswith('prazo'):
                if case=='prazo no canal':
                    main.live_catalog=cache
                raise TempoConsultaYouTube('A consulta demorou além do prazo.')
            if case=='normal':
                return Midia(video,(),title='PTN 18:20 '+day[8:10]+'/'+day[5:7]+'/'+day[:4])
            if case=='outra recusa':
                raise ConsultaYouTubeRestrita('HTTP 429')
            raise VerificacaoYouTubeNecessaria('O YouTube pede verificação.')

        def monitor(media,channel,item,actual,*_,**_kwargs):
            assert media.id==video and channel==actual==preferred
            played.append(media.browser)
            finish()

        with patch.object(main,'state',snapshot), patch.object(main,'time',clock), \
             patch.object(main,'live_catalog',catalog), patch.object(main,'resolver',resolve), \
             patch.object(main,'catalog',return_value=entries), \
             patch.object(main,'capture_status',return_value=True), patch.object(main,'monitor',monitor), \
             patch.object(main,'live_order',return_value=[reader]), patch.object(main.log,'warning'), \
             patch.object(main,'os',SimpleNamespace(name='nt')), patch.object(main.config,'MODO_PLACAR',False):
            try:main.live()
            except EndTest:pass
        assert played==([] if expected is None else [expected]),(case,played,calls)
        if expected is not None:
            address = 'https://www.youtube.com/'+preferred+'/live' if not announced and catalog is None else watch
            assert calls==[address],(case,calls)


testar_chrome_apos_verificacao()
print('O Chrome autorizado aceita live pública do canal preferencial após verificação ou prazo excedido com catálogo válido.')


def testar_chrome_nao_descarta_live_atrasada():
    channel = CHANNELS[0]
    video = 'JB_0123-xyz'
    slot = dict(Day=day, Name='PTN', Time='18:20',
                Source='Canal · '+channel, Video=video)
    snapshot = dict(day=day, slots=[slot], results=[])
    late = main.slot_time(slot) + 60 * 60

    with patch.object(main, 'state', snapshot), patch.object(main.time, 'time', return_value=late):
        assert main.browser_slot(channel, video, snapshot) == slot
        assert main.browser_slot(channel, 'OUTRO-video', snapshot) is None
        snapshot['results'] = [dict(Day=day, Name='PTN', Prize=i) for i in range(1, 8)]
        assert main.browser_slot(channel, video, snapshot) is None


testar_chrome_nao_descarta_live_atrasada()
print('Um anúncio atrasado continua elegível enquanto faltar prêmio; vídeo antigo completo não prende o Leitor.')


def testar_chrome_recupera_video_ja_capturado_apos_timeout():
    from types import SimpleNamespace
    from stream_capture import TempoConsultaYouTube, url_do_video

    class EndTest(BaseException):
        pass

    channel = CHANNELS[0]
    video = 'JB_0123-xyz'
    slot = dict(Day=day, Name='PTN', Time='18:20',
                Source='Canal · '+channel, Video=video)
    snapshot = dict(day=day, captureID='cap', slots=[slot], results=[],
                    focus=slot, pair=None, stage='Preparação',
                    resumeLive=dict(Day=day, Reader=channel, Video=video),
                    prefs=dict(Channel=channel, Running=True, BrowserPlayback=True))
    played = []

    def resolve(address, **_):
        assert address == url_do_video(video)
        raise TempoConsultaYouTube('Consulta vencida')

    def monitor(media, *_args, **_kwargs):
        played.append((media.id, media.browser))
        raise EndTest

    clock = SimpleNamespace(time=main.time.time, monotonic=main.time.monotonic,
                            sleep=lambda _: (_ for _ in ()).throw(EndTest()))
    with patch.object(main, 'state', snapshot), patch.object(main, 'resolver', resolve), \
         patch.object(main, 'monitor', monitor), patch.object(main, 'time', clock), \
         patch.object(main, 'capture_status', return_value=True), \
         patch.object(main, 'catalog_live_video', return_value=None), \
         patch.object(main, 'os', SimpleNamespace(name='nt')), \
         patch.object(main.config, 'MODO_PLACAR', False):
        try:
            main.live()
        except EndTest:
            pass
    assert played == [(video, True)], played


testar_chrome_recupera_video_ja_capturado_apos_timeout()
print('O Chrome recupera o mesmo vídeo já capturado quando o yt-dlp excede o prazo.')


def testar_nova_live_confirmada_tem_prioridade_apos_rodada_completa():
    from copy import deepcopy
    from types import SimpleNamespace
    from stream_capture import url_do_video

    class EndTest(BaseException):
        pass

    channel = CHANNELS[5]
    old, new = 'PTM0123-xyz', 'PTV0123-xyz'
    old_slot = dict(Day=day, Name='PTM', Time='11:20', Video=old, Source='Canal · '+channel)
    new_slot = dict(Day=day, Name='PTV', Time='16:20', Video=new, Source='Canal · '+channel)
    previous = dict(Day=day, Reader=channel, Video=old)
    titles = {old: 'PTM 11:20 23/12/2026', new: 'PTV 16:20 23/12/2026'}

    for completed, recent, expected in ((True, True, new), (False, True, old), (True, False, old)):
        snapshot = dict(day=day, captureID='capture', slots=[old_slot,new_slot], focus=new_slot,
                        pair=None, results=[], prefs=dict(Channel=channel, Running=True),
                        completedLive=previous if completed else None, resumeLive=None if completed else previous)
        original = deepcopy(snapshot)
        clock = SimpleNamespace(monotonic=lambda: 10, time=time.time)
        cache = ((channel,day,'capture'), {channel:(20 if recent else 10,(old,new))})
        queries, played = [], []

        def resolve(address, **_options):
            queries.append(address)
            video = next(id for id in titles if address == url_do_video(id))
            return Midia(video, (), title=titles[video])

        def monitor(media, preferred, slot, reader, *_args, **_options):
            played.append((media.id, preferred, slot['Name'], reader))
            raise EndTest

        with patch.object(main, 'state', snapshot), patch.object(main, 'time', clock), \
             patch.object(main, 'live_catalog', cache), patch.object(main, 'resolver', resolve), \
             patch.object(main, 'monitor', monitor), patch.object(main, 'capture_status', return_value=True), \
             patch.object(main.config, 'MODO_PLACAR', False):
            try:
                main.live()
            except EndTest:
                pass

        assert queries == [url_do_video(expected)], (completed, recent, queries)
        assert played == [(expected,channel,'PTV' if expected==new else 'PTM',channel)], played
        assert snapshot == original


testar_nova_live_confirmada_tem_prioridade_apos_rodada_completa()
print('Nova live confirmada da rodada ganha prioridade após concluir a anterior, no mesmo canal.')


def testar_url_do_mesmo_video_sem_quadro():
    from copy import deepcopy
    from types import SimpleNamespace
    from stream_capture import Entrada, TEMPO_PRIMEIRO_QUADRO, url_do_video

    class EndTest(BaseException):pass

    preferred,reader=CHANNELS[5],CHANNELS[4]
    video_id='JB_0123-xyz'
    direct=url_do_video(video_id)
    route='https://www.youtube.com/'+reader+'/live'
    slot=dict(Day=day,Name='PTN',Time='18:20',Source='Canal · '+reader,Video=video_id)
    first=Midia(video_id,(Entrada('http://127.0.0.1/primeira'),),title='PTN 18:20 23/12/2026')
    restored=Midia(video_id,(Entrada('http://127.0.0.1/renovada'),),title=first.title)
    for case in ('sem quadro','quadro vencido','quadro recente'):
        recent=case=='quadro recente'
        saved=dict(Video=video_id,Reader=reader,Day=day)
        snapshot=dict(day=day,slots=[slot],captureID='cap',focus=slot,pair=None,results=[],resumeLive=saved,
                      prefs=dict(Running=True,Channel=preferred,Voice=False,Crop=None))
        original=deepcopy(snapshot)
        clock=SimpleNamespace(now=0,time=time.time)
        def advance(seconds):
            clock.now+=seconds
            if clock.now>60:raise EndTest
        clock.sleep=advance
        clock.monotonic=lambda:clock.now
        queries,reports,read=[],[],[]
        first_frame,next_frame=object(),object()

        def resolve(address,*,parada,confirmar_fim=False):
            queries.append((address,confirmar_fim,clock.now))
            if address==direct and (not recent or len(queries)==1):return first
            return restored

        def feed(media,video,audio,stop,*,finished,**kwargs):
            if media.entradas==first.entradas:
                clock.now+=TEMPO_PRIMEIRO_QUADRO
                if case!='sem quadro':video.put((first_frame,0,clock.now-(0 if recent else 9)))
            else:
                video.put((next_frame,0,clock.now))
            finished.set()

        def report(key,value,**data):
            if key=='youtube':reports.append(data)
            return True

        def examine(image,*args,**kwargs):
            read.append((image,clock.now))
            if image is next_frame:raise EndTest
            return []

        with patch.object(main,'state',snapshot),patch.object(main,'resolver',resolve), \
             patch.object(main,'report',report),patch.object(main,'time',clock), \
             patch.object(main,'uses_isolated_capture',return_value=True),patch('capture_worker.feed',feed), \
             patch.object(main,'board',SimpleNamespace(read_all=examine),create=True):
            try:main.live()
            except EndTest:pass
        retry=TEMPO_PRIMEIRO_QUADRO+1
        assert queries==[(direct,True,0),(direct if recent else route,recent,retry)],(case,queries)
        assert read==([(first_frame,TEMPO_PRIMEIRO_QUADRO)] if recent else [])+[(next_frame,retry)],(case,read)
        assert reports and all((r['Channel'],r['CaptureID'],r['Reader'],r['LiveVideo'])==
                               (preferred,'cap',reader,video_id) and not r.get('ReleaseLive') for r in reports),reports
        assert snapshot==original


testar_url_do_mesmo_video_sem_quadro()
print('A URL do mesmo vídeo sem quadro recente libera /live após a primeira falha de captura.')


def testar_troca_sem_primeiro_quadro():
    from copy import deepcopy
    from types import SimpleNamespace
    from stream_capture import url_do_video
    class EndTest(BaseException):pass

    preferred,reader=CHANNELS[5],CHANNELS[4]
    old,bad,good='JB_0123-xyz','JB_4567-xyz','JB_7890-xyz'
    route='https://www.youtube.com/'+reader+'/live'
    slot=dict(Day=day,Name='COR',Time='21:30',Video=good,Source='Canal · '+reader)
    for case in ('erro','sem quadro','quadro vencido','registro expirado','registro repetido'):
        saved=dict(Video=old,Reader=reader,Day=day)
        snapshot=dict(day=day,slots=[slot],captureID='cap',focus=None,pair=None,results=[],
                      prefs=dict(Running=True,Channel=preferred,Voice=False,Crop=None),completedLive=saved)
        original=deepcopy(snapshot)
        clock=SimpleNamespace(now=0,time=time.time)
        def advance(seconds):
            clock.now+=seconds
            if clock.now>40:raise EndTest
        clock.sleep=advance
        clock.monotonic=lambda:clock.now
        queries,played,registered,read,failed=[],[],[],[],[]
        frame=object()

        def resolve(address,*,parada,confirmar_fim=False):
            queries.append((address,confirmar_fim))
            if len(queries)>10 or (address==url_do_video(good) and confirmar_fim):raise EndTest
            if address==route:return Midia(bad,(),title='COR 21:30 23/12/2026')
            if address==url_do_video(good):return Midia(good,(),title='COR 21:30 23/12/2026')
            raise ErroCaptura('Consulta indisponível')

        def feed(media,video,audio,stop,*,finished,**kwargs):
            played.append((media.id,clock.now))
            if media.id==good:
                stop.wait=advance  # simula o intervalo entre tentativas de registro
                video.put((frame,0,clock.now))
            elif case=='erro':raise ErroCaptura('Falha ao abrir')
            elif case=='quadro vencido':video.put((object(),0,clock.now-9))
            elif case=='registro expirado':video.put((object(),0,clock.now-7))
            else:stop.wait(.05)
            finished.set()

        def report(key,value,**data):
            if key=='youtube' and data.get('LiveVideo') and data.get('PreviewID'):
                if case in ('registro expirado','registro repetido') and not failed:
                    failed.append(data['LiveVideo'])
                    # O último quadro pode vencer durante a falha da central.
                    advance(2)
                    return None
                registered.append((data['LiveVideo'],data['Reader']))
                snapshot.update(completedLive=None,resumeLive=dict(Video=data['LiveVideo'],Reader=reader,Day=day))
            return True

        def examine(image,*args,**kwargs):
            read.append((image,registered[-1]))
            return []

        with patch.object(main,'state',snapshot),patch.object(main,'resolver',resolve), \
             patch.object(main,'report',report),patch.object(main,'time',clock), \
             patch.object(main,'uses_isolated_capture',return_value=True),patch('capture_worker.feed',feed), \
             patch.object(main,'board',SimpleNamespace(read_all=examine),create=True),patch.object(main.log,'warning'):
            try:main.live()
            except EndTest:pass
        assert played==[(bad,10),(good,15)],(case,played,queries)
        if case=='registro expirado':assert failed==[bad],failed
        if case=='registro repetido':assert failed==[good],failed
        assert set(registered)=={(good,reader)},(case,registered)
        assert read==[(frame,(good,reader))],(case,read)
        assert queries[-1]==(url_do_video(good),True),queries
        for field in ('prefs','slots','results'):assert snapshot[field]==original[field]


testar_troca_sem_primeiro_quadro()
print('A troca de vídeo aguarda confirmação da central com quadro recente e entrega o primeiro quadro ao OCR.')
