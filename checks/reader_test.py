"""Validação offline. Usa dados sintéticos e não se conecta ao OBS ou ao YouTube."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'motor'))
from board import Verify,animal
from channel import parse,schedule
from stream_capture import FluxoAoVivo
from io import BytesIO
import queue,threading
import main
import numpy as np

def run():
    assert animal("0100")==25 and animal("0194")==24
    v=Verify()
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
            return [type('Segment',(),{'text':'zero um nove quatro'})()],None
    main.whisper=MockVoice()
    main.state={'prefs':{'Voice':True}}
    main.report=lambda *args:None
    q.put((np.zeros(48000,dtype=np.float32),1.5))
    main.speak(q,out,end)
    assert out.get_nowait()==({'0194'},1.5)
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
assert merge_catalogs(dict(reversed(list(cats.items()))),day)[0]['Time']=='14:20'
assert merge_catalogs({CHANNELS[4]:cats[CHANNELS[4]]},day)[0]['Time']=='14:15'
assert merge_catalogs({c:cats[c] for c in (CHANNELS[4],CHANNELS[0])},day)[0]['Time']=='14:15'
print('5 canais, data curta, Federal, LOOK, maioria, desempate e fonte única OK')

from board import Board
reader=Board.__new__(Board)
fed=dict(Name='FEDERAL',Time='20:00',Day=day)
for title,count in [('LOTERIA FEDERAL 23/12/2026',1),('LOTERIA FEDERAL 22/12/2026',0),
 ('LOOK-GO 18h20 23/12/2026',0),('FEDERAL 21:30 23/12/2026',0),('FEDERAL',0)]:
    reader.scan=lambda *a:[(title,.99),('0194',.99),('24',.99)]+[('',0)]*12
    assert len(reader.read(None,fed,None,CHANNELS[4])[0])==count
print('Federal com data sem hora, dia trocado, outra loteria e hora divergente OK')

from board import OcrAudit
ppt=dict(Day=day,Time="09:20",Name="PPT")
look=dict(ppt,Name="LOOK 09")
main.state={'day':day,'slots':[ppt,look]}
assert main.targets(ppt,CHANNELS[2])==[ppt,look]
assert main.targets(ppt,CHANNELS[1])==[ppt]
assert main.targets(look,CHANNELS[2])==[look]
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
pair=reader.read_all(None,[ppt,look],[.01,.14,.98,.75],CHANNELS[2],ppt)
assert calls==[None] and not pair[0][0] and 1 in pair[1][0]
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
