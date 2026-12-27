"""Exercita os recortes, a captura e a publicação do OCR com imagens originais de ensaio."""

import argparse
from contextlib import nullcontext
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'motor'))
from board import Board, FEDERAL, LAYOUTS, PAIRED, Verify, animal
from channel import CHANNELS
import config
import main
from stream_capture import Entrada, Midia

DAY = '2026-12-23'
RIO = dict(Name='PPT', Time='09:20', Day=DAY)
LOOK = dict(RIO, Name='LOOK 09')
FED = dict(RIO, Name='FEDERAL', Time='20:00')
NUMBERS = ('0194', '0100', '0001', '5934', '5492', '8013', '982')
FEDERAL_NUMBERS = ('05412', '81234', '00001', '15934', '55492', '8013', '982')


def table(channel, slot, *, model=False, wrong_date=False):
    """Desenha as células numa superfície própria, sem usar imagens de sorteios."""
    sixth = channel == 5
    federal = slot['Name'] == 'FEDERAL'
    date = '22/12/2026' if wrong_date else '23/12/2026'
    region = 'LOOK' if slot['Name'].startswith('LOOK ') else slot['Name']
    values = FEDERAL_NUMBERS if federal else NUMBERS
    labels = {}
    image = np.full((506, 900, 3) if sixth else (810, 1440, 3), 255, dtype=np.uint8)

    def write(rect, label, scale=3):
        x1, y1, x2, y2 = (int(coord * scale) for coord in rect)
        if model:
            font = cv2.FONT_HERSHEY_SIMPLEX
            (w, h), baseline = cv2.getTextSize(label, font, 1, 2)
            size = min((x2-x1-5)/w, (y2-y1-4)/(h+baseline))
            thickness = 1 if size < .7 else 2 if size < 1.1 else 3
            (w, h), _ = cv2.getTextSize(label, font, size, thickness)
            cv2.putText(image, label, ((x1+x2-w)//2, (y1+y2+h)//2), font, size,
                        (0,0,0), thickness, cv2.LINE_AA)
        else:
            marker = len(labels) + 16
            x, y = (x1+x2)//2, (y1+y2)//2
            image[y-3:y+4, x-3:x+4] = marker
            labels[marker] = label

    if sixth:
        write((55,98,415,119),f"{region} {slot['Time']} {date}",1)
        for row,number in enumerate(values):
            mid = 169+round(row*49.5)
            displayed = number[:-3]+'.'+number[-3:] if federal and row<5 else number
            write((84,mid-15,208,mid+15),displayed,1)
            write((217,mid-15,260,mid+15),str(animal(number)).zfill(2),1)
    else:
        if federal:
            head,n,g,centers,radius = FEDERAL[channel]
        elif region=='LOOK' and channel in PAIRED:
            head,n,g,centers,radius = PAIRED[channel]
        else:
            head,n,g,centers,radius = LAYOUTS[channel]
            if channel==0 and len(region)>2:
                head=(77,14,171,27)
        heading=f"{region} {slot['Time']}"
        if channel!=0 and (channel!=2 or federal):heading+=' '+date
        write(head,heading)
        if channel==2 and not federal:
            write((291,41,339,51),date)
        for row,(mid,number) in enumerate(zip(centers,values)):
            displayed = number[:-3]+'.'+number[-3:] if federal and row<5 else number
            write((n[0],mid-radius,n[1],mid+radius),displayed)
            write((g[0],mid-radius,g[1],mid+radius),str(animal(number)).zfill(2))
    return image, labels, values


def marked_board(labels):
    """Substitui somente a inferência. O recorte real precisa localizar cada célula."""
    reader = Board.__new__(Board)
    def predict(boxes, batch_size):
        found = []
        for box in boxes:
            counts = np.bincount(box[:,:,0].ravel(), minlength=256)
            present = [n for n in labels if counts[n] >= 9]
            found.append((labels[max(present,key=lambda n: counts[n])],.99) if present else ('',0))
        return found
    reader.predict = predict
    return reader


class OCRTests(unittest.TestCase):
    def test_all_channel_layouts(self):
        for index, channel in enumerate(CHANNELS):
            for slot in (RIO,LOOK,FED):
                with self.subTest(channel=channel, round=slot['Name']):
                    image, labels, expected = table(index,slot)
                    rows,_ = marked_board(labels).read(image,slot,channel=channel,announced=slot)
                    self.assertEqual([rows[i][0] for i in sorted(rows)],list(expected))

    def test_crop_can_fill_gaps_and_reject_conflicting_numbers(self):
        read=Board.__new__(Board)
        values=[('PPT 09:20 23/12/2026',.99)]
        for number in NUMBERS:
            values += [(number,.97),(str(animal(number)),.99)]
        crop=[.12,.12,.70,.70]
        partial=values[:5]+[('',0)]*10
        uncropped=values[:]
        uncropped[1:3]=[('0001',.99),('1',.99)]
        read.scan=lambda frame,layout,area,*args: partial if area is crop else uncropped
        rows,_=read.read(None,RIO,crop,CHANNELS[3],RIO)
        self.assertEqual([rows[i][0] for i in sorted(rows)],list(NUMBERS[1:]))
        uncropped[1:3]=values[1:3]
        rows,_=read.read(None,RIO,crop,CHANNELS[3],RIO)
        self.assertEqual([rows[i][0] for i in sorted(rows)],list(NUMBERS))

    def test_title_fallback_requires_date_in_the_image(self):
        before=main.slot_time(RIO)
        snapshot={'day':DAY,'slots':[RIO,LOOK],'results':[]}
        selected=main.identify_live(Midia('generic',(),title='Ao vivo'),snapshot,before)
        self.assertTrue(selected['OCRHeader'])
        self.assertIsNone(main.identify_live(Midia('old',(),title='Ao vivo 22/12/2026'),snapshot,before))
        self.assertIsNone(main.identify_live(Midia('early',(),title='Ao vivo'),snapshot,before-601))
        image,labels,_=table(0,RIO)
        reader=marked_board(labels)
        self.assertEqual(reader.read_all(image,[RIO],channel=CHANNELS[0],require_date=True)[0][0],{})
        for wrong_date in [False,True]:
            image,labels,_=table(2,RIO,wrong_date=wrong_date)
            accepted=marked_board(labels).read_all(image,[RIO,LOOK],channel=CHANNELS[2],require_date=True)
            self.assertEqual(len(accepted[0][0]),0 if wrong_date else 7)
            self.assertFalse(accepted[1][0])

    def test_look_date_fallback_needs_a_dated_live_and_visual_round(self):
        values=[('LOOK 09:20',.99)]
        for number in NUMBERS:
            values.extend(((number,.99),(str(animal(number)),.99)))
        values.append(('',0))
        rows,_=Board.decode(values,LOOK,2,RIO)
        self.assertEqual([rows[i][0] for i in sorted(rows)],list(NUMBERS))
        self.assertFalse(Board.decode(values,LOOK,2,RIO,require_date=True)[0])
        self.assertFalse(Board.decode(values,LOOK,2,dict(RIO,Day='2026-12-22'))[0])
        self.assertFalse(Board.decode(values,LOOK,2,None)[0])
        self.assertFalse(Board.decode([('LOOK 09:20 22/12/2026',.99)]+values[1:],LOOK,2,RIO)[0])
        self.assertFalse(Board.decode([('LOOK 09:20 23/12/',.99)]+values[1:],LOOK,2,RIO)[0])
        self.assertFalse(Board.decode([('LOOK 11:20',.99)]+values[1:],LOOK,2,RIO)[0])
        self.assertFalse(Board.decode(values[:-1]+[('22/12/2026',.79)],LOOK,2,RIO)[0])

    def test_silent_visual_confirmation_does_not_count_duplicate_frames(self):
        check=Verify()
        sample={1:('0194',.92)}
        self.assertFalse(list(check.video(sample,0)))
        self.assertFalse(list(check.video(sample,0)))
        self.assertFalse(list(check.video(sample,1)))
        self.assertEqual(list(check.video(sample,2)),[(1,'0194','OCR em 3 quadros')])
        check=Verify()
        self.assertFalse(list(check.video(sample,0)))
        self.assertFalse(list(check.video({1:('0100',.92)},1)))
        self.assertFalse(list(check.video(sample,2)))
        self.assertFalse(list(check.video(sample,3)))
        self.assertEqual(list(check.video(sample,4)),[(1,'0194','OCR em 3 quadros')])
        self.assertFalse(list(Verify().video({1:('0001',.84)},1)))

    def test_live_and_archived_results_use_same_reader_and_retry_publication(self):
        image,labels,expected=table(2,RIO)
        kind=CHANNELS[2]
        snapshot={'day':DAY,'slots':[RIO,LOOK], 'results':[],
                  'prefs':{'Running':True,'Channel':kind,'Crop':None,'Voice':False}}
        def feed(media,video,audio,stop,*,com_audio,finished,notify):
            self.assertFalse(com_audio)
            video.put((image,1,time.monotonic()))
            finished.set()
        attempts=[]
        def accept(**request):
            attempts.append(request['Result'])
            if len(attempts)==1:raise TimeoutError('tempo de ensaio')
            snapshot['results'].append(request['Result'])
            return snapshot
        with patch.object(main,'state',snapshot), patch.object(main,'board',marked_board(labels),create=True), \
             patch.object(main,'report',return_value=snapshot), patch.object(main,'feed',feed), \
             patch.object(main,'send',side_effect=accept), \
             patch.object(main,'save_preview'), \
             patch.object(main.time,'time',return_value=main.slot_time(RIO)+1):
            main.monitor(Midia('fixture',()),kind,RIO,kind)
            self.assertEqual([r['Number'] for r in snapshot['results']],list(expected))
            self.assertEqual(len(attempts),8)
            self.assertTrue(all(r['Origin']=='OCR' for r in snapshot['results']))
            snapshot['results'].clear()
            counts=main.recover_recording(kind,RIO,kind,[image])
            self.assertEqual(counts[RIO['Name']],7)
            self.assertEqual([r['Number'] for r in snapshot['results']],list(expected))
            self.assertTrue(all(r['Origin']=='Arquivo do canal' for r in snapshot['results']))

    def test_capture_stays_active_when_input_has_no_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip=Path(tmp)/'sintetico.mkv'
            subprocess.run([config.FFMPEG,'-v','error','-nostdin','-f','lavfi',
                            '-i','testsrc2=size=320x240:rate=12','-t','4','-c:v',
                            'mpeg4','-threads','2','-an',str(clip)],check=True,timeout=20)
            video,audio=queue.Queue(20),queue.Queue(5)
            ended=threading.Event()
            main.feed(Midia('fixture',(Entrada(str(clip)),),local=True),video,audio,ended)
            self.assertTrue(ended.is_set())
            self.assertGreaterEqual(video.qsize(),4)
            self.assertTrue(audio.empty())
            self.assertEqual(video.get_nowait()[0].shape,(240,320,3))

    def test_portal_rechecks_ocr_after_all_prizes_are_present(self):
        import look
        class EndCycle(Exception):
            pass
        records=[dict(RIO,Prize=i,Number=n,Origin='OCR') for i,n in enumerate(NUMBERS,1)]
        snapshot={'day':DAY,'slots':[RIO],'results':records,
                  'prefs':{'Running':True,'Channel':CHANNELS[0]}}
        numbers={i:n for i,n in enumerate(NUMBERS,1)}
        numbers[1]='0101'
        class Portal:
            SOURCES={'Certo':'fixture'}
            @staticmethod
            def parse_page(*args):
                return {RIO['Name']:numbers}
        with patch.object(main,'state',snapshot),patch.object(look,'get_one',return_value='tabela'), \
             patch.object(main,'send',return_value=snapshot) as send, \
             patch.object(main,'report',return_value=snapshot) as report, \
             patch.object(main.time,'time',return_value=main.slot_time(RIO)+10), \
             patch.object(main.time,'sleep',side_effect=EndCycle):
            with self.assertRaises(EndCycle):main.portal_monitor('rio',Portal)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs['Result']['Number'],'0101')
        self.assertEqual(send.call_args.kwargs['Result']['Prize'],1)
        self.assertIn('6 conferidos após OCR',report.call_args.args[1])
        self.assertEqual(records[0]['Number'],'0194')


def native(model_dir):
    from voice_runtime import preparar_voz
    preparar_voz()
    import paddleocr
    original=paddleocr.TextRecognition
    cache=patch.object(paddleocr,'TextRecognition',side_effect=lambda **kw:original(model_dir=model_dir,**kw))
    with cache if model_dir else nullcontext():
        reader=Board()
        for index,channel in enumerate(CHANNELS):
            for slot in (RIO,LOOK,FED):
                image,_,expected=table(index,slot,model=True)
                rows,msg=reader.read(image,slot,channel=channel,announced=slot)
                actual=[rows[i][0] for i in sorted(rows)]
                assert actual==list(expected), (channel,slot['Name'],msg,actual)
                check=Verify()
                accepted=[value for pts in (0,1,2) for _,value,_ in check.video(rows,pts)]
                assert len(accepted)==7 and set(accepted)==set(expected), (channel,slot['Name'],rows)
                print(f'{channel} · {slot["Name"]} · 7/7 OCR nativo',flush=True)
        image,_,_=table(5,FED,model=True,wrong_date=True)
        assert not reader.read(image,FED,channel=CHANNELS[5],announced=FED)[0]
        print('Data de outra rodada rejeitada pelo OCR nativo',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--real',action='store_true')
    parser.add_argument('--model-dir')
    args=parser.parse_args()
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(OCRTests))
    if not result.wasSuccessful():sys.exit(1)
    if args.real:native(args.model_dir)
