"""Exercita os recortes, a captura e a publicação do OCR com imagens originais de ensaio."""

import argparse
from contextlib import closing, nullcontext
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, call, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'motor'))
from board import Board, FEDERAL, FELICIDADE_DATA_LARGA, FELICIDADE_QUADRO_LARGO, LAYOUTS, PAIRED, Verify, animal
from channel import CHANNELS
import config
import main
from ocr_retry import CellReader, recognize_digits, white_cell
from stream_capture import Entrada, Midia

DAY = '2026-12-23'
RIO = dict(Name='PPT', Time='09:20', Day=DAY)
LOOK = dict(RIO, Name='LOOK 09')
FED = dict(RIO, Name='FEDERAL', Time='20:00')
NUMBERS = ('0194', '0100', '0001', '5934', '5492', '1721', '019')
FEDERAL_NUMBERS = ('05412', '81234', '00001', '15934', '55492', '8073', '982')


def table(channel, slot, *, model=False, wrong_date=False, felicidade_larga=False):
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
        elif felicidade_larga:
            head,n,g,centers,radius = FELICIDADE_QUADRO_LARGO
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
            write(FELICIDADE_DATA_LARGA if felicidade_larga else (291,41,339,51),date)
        for row,(mid,number) in enumerate(zip(centers,values)):
            displayed = number[:-3]+'.'+number[-3:] if federal and row<5 else number
            if felicidade_larga and row==5:
                displayed='2'+number[:1]+'.'+number[1:]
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



JB_RIGHT=("3105","5402","0784","3988","0206","3485","773")

def jb_novo(*,model=False,wrong_date=False,empty=False):
    """Quadro sintético dimensionado pelos limites visíveis do sinal 16:9."""
    image=np.full((720,1280,3),(80,28,46),dtype=np.uint8)
    labels={}
    stamp='27/12/2026' if wrong_date else '28/12/2026'
    def field(rect,label):
        x,y,r,b=rect
        cv2.rectangle(image,(x,y),(r,b),(255,255,255),-1)
        if not label:return
        if model:
            font=cv2.FONT_HERSHEY_SIMPLEX
            thick=2
            (w,h),base=cv2.getTextSize(label,font,1,thick)
            scale=min((r-x-40)/w,(b-y-12)/(h+base),1.25)
            (w,h),_=cv2.getTextSize(label,font,scale,thick)
            cv2.putText(image,label,((x+r-w)//2,(y+b+h)//2),font,scale,(0,0,0),thick,cv2.LINE_AA)
        else:
            i=len(labels)+15
            labels[i]=label
            u,v=(x+r)//2,(y+b)//2
            image[v-4:v+4,u-4:u+4]=i
    field((23,118,629,172),'CORUJA-RIO 21h30 '+stamp)
    field((643,118,1247,172),'LOOK-GO 21h20 '+stamp)
    for i,(top,lower) in enumerate([(186,242),(249,305),(312,368),(375,430),(438,494),(500,556),(563,619)]):
        for a,b,c,d,nums in [(181,326,332,405,NUMBERS),(810,944,951,1024,JB_RIGHT)]:
            number=nums[i]
            field((a,top,b,lower),'' if empty else number)
            field((c,top,d,lower),'' if empty else str(animal(number)).zfill(2))
    return image,labels

JB_SLOTS=[dict(Day='2026-12-28',Name=name,Time='21:30') for name in ('COR','LOOK 21')]


BOM_COMPACT_SLOTS = [dict(RIO, Name=name, Time='14:20') for name in ('PT', 'LOOK 14')]


def bom_compact(*, model=False, positions=7):
    """Desenha as duas faixas altas e as células compactas em um quadro de ensaio."""
    image = np.full((720, 1280, 3), 249, dtype=np.uint8)
    labels = {}

    def field(x, y, text, *, heading=False):
        if model:
            scale = .98 if heading else .90
            color = (255, 255, 255) if heading else (0, 0, 0)
            (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
            cv2.putText(image, text, (x-w//2, y+h//2), cv2.FONT_HERSHEY_SIMPLEX,
                        scale, color, 2, cv2.LINE_AA)
        else:
            marker = len(labels) + 16
            labels[marker] = text
            image[y-4:y+4, x-4:x+4] = marker

    for left, right, x, group, band, title, values in (
        (30, 614, 158, 278, (80, 142, 10), 'PT 14:20', NUMBERS),
        (670, 1253, 798, 916, (6, 10, 190), 'LOOK 14:20', JB_RIGHT),
    ):
        cv2.rectangle(image, (left, 34), (right, 83), band, -1)
        cv2.rectangle(image, (left, 88), (right, 119), (127, 134, 10), -1)
        field((left+right)//2, 61, title, heading=True)
        for index, number in enumerate(values[:positions]):
            y = 153 + 64*index
            field(x, y, number)
            field(group, y, str(animal(number)).zfill(2))
    return image, labels


class OCRTests(unittest.TestCase):
    def test_bom_compact_reads_each_position_in_both_tables(self):
        for count in (1, 7):
            with self.subTest(positions=count):
                image, labels = bom_compact(positions=count)
                reader = marked_board(labels)
                both = reader.read_all(image, BOM_COMPACT_SLOTS, channel=CHANNELS[0],
                                       announced=BOM_COMPACT_SLOTS[0], live=True)
                for (rows, detail), numbers in zip(both, (NUMBERS, JB_RIGHT), strict=True):
                    self.assertEqual([(i, row[0]) for i, row in sorted(rows.items())],
                                     list(enumerate(numbers[:count], 1)), detail)
        for announced in (None, dict(BOM_COMPACT_SLOTS[0], Day='2026-12-22')):
            with self.subTest(announced=announced):
                both = reader.read_all(image, BOM_COMPACT_SLOTS, channel=CHANNELS[0], announced=announced, live=True)
                self.assertFalse(any(rows for rows, _ in both))

    def test_jb_dupla_mais_baixa(self):
        from board import jb_double_table
        for wrong,empty in ((False,False),(True,False),(False,True)):
            image,labels=jb_novo(wrong_date=wrong,empty=empty)
            self.assertTrue(jb_double_table(image))
            reader=marked_board(labels)
            both=reader.read_all(image,JB_SLOTS,channel=CHANNELS[4],announced=JB_SLOTS[0],live=True)
            for index,(rows,msg) in enumerate(both):
                self.assertEqual([rows[p][0] for p in sorted(rows)],[] if wrong or empty else list((NUMBERS,JB_RIGHT)[index]))
                if empty:self.assertTrue(msg.endswith('0/7'))
        old,_,_=table(4,FED)
        self.assertFalse(jb_double_table(old))
        self.assertFalse(jb_double_table(None))


    def test_native_batches_preserve_prize_order_with_different_crop_widths(self):
        reader=Board.__new__(Board)
        reader.lock=threading.Lock()
        reader.fast=True
        widths=(360,124,43,124,43,360,43,124,43)
        images=[np.full((40,width,3),i,dtype=np.uint8) for i,width in enumerate(widths)]
        def recognize(boxes,batch_size):
            self.assertLessEqual(batch_size,4)
            return [dict(rec_text=str(int(image[0,0,0])),rec_score=.99) for image in boxes]
        reader.reader=Mock()
        reader.reader.predict.side_effect=recognize
        self.assertEqual(reader.predict(images,15),[(str(i),.99) for i in range(len(images))])

    def test_white_rounded_group_is_empty_but_a_zero_is_not(self):
        blank=np.full((40,43,3),60,dtype=np.uint8)
        cv2.circle(blank,(21,20),20,(255,255,255),-1)
        self.assertTrue(white_cell(blank))
        zero=blank.copy();cv2.putText(zero,'0',(8,32),cv2.FONT_HERSHEY_SIMPLEX,1.0,(0,0,0),2)
        self.assertFalse(white_cell(zero))

    def test_cell_cache_reuses_digits_but_checks_changed_date_pixels(self):
        def cell(value):
            image=np.full((48,150,3),255,dtype=np.uint8)
            cv2.putText(image,value,(8,34),cv2.FONT_HERSHEY_SIMPLEX,.9,(10,10,10),2)
            return image
        header,number=cell('28/12'),cell('5864')
        read=Mock(side_effect=[[('28/12',.99),('5864',.99)],[('29/12',.99)],[('4504',.99)]])
        cached=CellReader(read)
        self.assertEqual(cached([header,number],2,numeric=[1])[1],('5864',.99))
        self.assertEqual(cached([header.copy(),number.copy()],2,numeric=[1])[1],('5864',.99))
        self.assertEqual(read.call_count,1)
        self.assertEqual(cached([cell('29/12'),number],2,numeric=[1])[0][0],'29/12')
        self.assertEqual(read.call_count,2)
        self.assertEqual(cached([cell('29/12'),cell('4504')],2,numeric=[1])[1][0],'4504')
        self.assertEqual(read.call_count,3)

    def test_cell_cache_skips_white_numbers_and_retries_uncertain_ones(self):
        blank=np.full((40,124,3),255,dtype=np.uint8)
        number=blank.copy();cv2.putText(number,'0100',(4,30),cv2.FONT_HERSHEY_SIMPLEX,.8,(10,10,10),2)
        read=Mock(side_effect=[[('0100',.89)],[('0100',.99)]])
        cached=CellReader(read,limit=1)
        self.assertEqual(cached([blank,number],2,numeric=[0,1]),[('',0),('0100',.89)])
        self.assertEqual(cached([blank,number],2,numeric=[0,1]),[('',0),('0100',.99)])
        self.assertEqual(read.call_count,2)
        self.assertEqual(cached([blank,number],2,numeric=[0,1]),[('',0),('0100',.99)])
        self.assertEqual(read.call_count,2)

    def test_cell_cache_rechecks_faded_ink_instead_of_reusing_high_confidence(self):
        def ink(level):
            image=np.full((40,124,3),255,dtype=np.uint8)
            cv2.putText(image,'0100',(4,30),cv2.FONT_HERSHEY_SIMPLEX,.8,(level,level,level),2)
            return image
        read=Mock(side_effect=[[('0100',.99)],[('0100',.73)]])
        cached=CellReader(read)
        self.assertEqual(cached([ink(130)],1,numeric=[0]),[('0100',.99)])
        self.assertEqual(cached([ink(220)],1,numeric=[0]),[('0100',.73)])
        self.assertEqual(read.call_count,2)

    def test_each_live_position_publishes_before_other_tables_and_before_schedule(self):
        # A live já mostra um prêmio; o resto do quadro ainda pode levar tempo
        # para ser examinado. Não esperar a outra tabela, a voz nem sete prêmios.
        for index in range(len(CHANNELS)):
            with self.subTest(channel=CHANNELS[index]):
                channel=CHANNELS[index]
                image,labels,numbers=table(index,RIO)
                frames=[]
                for count in (1,2,2):
                    partial=image.copy()
                    for marker,label in labels.items():
                        if label in numbers[count:]:
                            partial[np.all(partial==marker,axis=2)]=255
                    frames.append(partial)
                snapshot={'day':DAY,'slots':[RIO,LOOK], 'results':[],
                          'prefs':{'Running':True,'Channel':channel,'Crop':None,'Voice':True}}
                reader=marked_board(labels)
                decode=reader.decode
                sixth=reader.sixth
                examined=[]
                def other_table(slot):
                    if slot['Name']!=RIO['Name']:
                        # A central já recebeu a posição antes de examinar
                        # uma tabela que ainda não apresentou resultado.
                        self.assertTrue(snapshot['results'],'Prêmio ficou preso na varredura das outras tabelas')
                        examined.append(slot['Name'])
                def examine(values,slot,*args,**kwargs):
                    other_table(slot)
                    return decode(values,slot,*args,**kwargs)
                def examine_sixth(values,slot,**kwargs):
                    other_table(slot)
                    return sixth(values,slot,**kwargs)
                def feed(media,video,audio,stop,*,finished,**kwargs):
                    for index,frame in enumerate(frames):
                        video.put((frame,index,time.monotonic()),timeout=3)
                    finished.set()
                def accept(**request):
                    result=request['Result']
                    self.assertGreater(main.slot_time(result),main.time.time())
                    snapshot['results'].append(result)
                    return snapshot
                with patch.object(main,'state',snapshot),patch.object(main,'board',reader,create=True), \
                     patch.object(Board,'decode',side_effect=examine), \
                     patch.object(Board,'sixth',side_effect=examine_sixth), \
                     patch.object(main,'feed',feed),patch.object(main,'speak'), \
                     patch.object(main,'report',return_value=snapshot), \
                     patch.object(main,'send',side_effect=accept),patch.object(main,'save_preview'), \
                     patch.object(main.time,'time',return_value=main.slot_time(RIO)-3600):
                    main.monitor(Midia('fixture',()),channel,dict(RIO,Video='fixture'),channel,
                                 preview_id='progressive-live')
                self.assertTrue(examined)
                self.assertEqual([(r['Prize'],r['Number']) for r in snapshot['results']],
                                 [(1,numbers[0]),(2,numbers[1])])
                self.assertTrue(all(r['Origin']=='OCR' for r in snapshot['results']))

    def test_look_sends_validated_prize_and_round_together(self):
        channel=CHANNELS[5]
        snapshot={'day':DAY,'slots':[RIO,LOOK],'results':[],'captureID':'captura',
                  'prefs':{'Running':True,'Channel':channel,'Crop':None,'Voice':False}}
        reader=Mock()

        def read(frame,slots,*args,on_read=None,**kwargs):
            results=[]
            for slot in slots:
                reading=({1:('0194',.99),2:('0100',.99)},'LOOK · 2/7') if slot['Name']==LOOK['Name'] else ({},'Aguardando quadro')
                results.append(reading)
                on_read(slot,reading)
            return results

        def feed(media,video,audio,stop,*,finished,**kwargs):
            video.put((object(),1,time.monotonic()))
            finished.set()

        def report(key,value,**data):
            if 'LiveRounds' in data:
                self.assertTrue(sent,'A ativação da cena atrasou a publicação')
            return True

        def accept(**data):
            self.assertTrue(data['Ack'])
            self.assertEqual(data['PreviewID'],'quadro-da-live')
            self.assertEqual(data['Result']['Name'],LOOK['Name'])
            sent.append(data)
            snapshot['results'].append(data['Result'])
            return True

        reader.read_all.side_effect=read
        for portal_first in (False,True):
            with self.subTest(portal_first=portal_first):
                sent=[]
                snapshot['results']=[dict(LOOK,Prize=1,Number='0194',Origin='LOOK · Fácil')] if portal_first else []
                with patch.object(main,'state',snapshot),patch.object(main,'board',reader,create=True), \
                     patch.object(main,'feed',feed),patch.object(main,'report',side_effect=report), \
                     patch.object(main,'send',side_effect=accept),patch.object(main,'save_preview'), \
                     patch.object(main.time,'time',return_value=main.slot_time(LOOK)-3600):
                    main.monitor(Midia('fixture',()),channel,RIO,channel,
                                 capture_id='captura',preview_id='quadro-da-live')
                self.assertEqual(sent[0]['LiveRounds'][0]['Name'],LOOK['Name'])
                self.assertEqual([d['Result']['Prize'] for d in sent],[2] if portal_first else [1,2])
                self.assertEqual([r['Origin'] for r in snapshot['results']],
                                 ['LOOK · Fácil','OCR'] if portal_first else ['OCR','OCR'])

    def test_obs_control_recovers_after_repeated_central_timeouts(self):
        class EndTest(BaseException):
            pass

        known={'prefs':{'Running':True},'text':'PTN'}
        current={'prefs':{'Running':True},'text':'LOOK'}
        send_errors=[TimeoutError() for _ in range(5)]
        adapter=Mock(client=True,receipt='GDI+ verificado')
        adapter.sync.return_value='Conectado'
        wake=Mock()
        wake.wait.side_effect=[None,EndTest()]
        with patch.object(main,'state',known), patch.object(main,'changed',wake), \
             patch.object(config,'MODO_PLACAR',False), \
             patch.object(main,'send',side_effect=[*send_errors,current,current]) as send, \
             patch.object(main,'status',return_value=current) as status, \
             patch.object(main.time,'sleep') as delay:
            with self.assertRaises(EndTest):
                main.control_obs(adapter)
            self.assertIs(main.state,current)
        self.assertEqual(send.call_count,7)
        self.assertEqual(delay.call_args_list,[call(1),call(2),call(4),call(8),call(8)])
        self.assertEqual(adapter.sync.call_args_list,[call(current),call(current)])
        self.assertEqual([entry for entry in status.call_args_list if entry.args[0]=='obs'],
                         [call('obs','Conectado · GDI+ verificado')])
        status.assert_any_call('obsPulse','')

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
        snapshot={'day':DAY,'slots':[RIO,LOOK],'results':[]}
        selected=main.identify_live(Midia('generic',(),title='Ao vivo'),snapshot)
        self.assertTrue(selected['OCRHeader'])
        self.assertIsNone(main.identify_live(Midia('old',(),title='Ao vivo 22/12/2026'),snapshot))
        unlisted=main.live_targets(selected,{'day':DAY,'slots':[]})
        self.assertIn('COR',[s['Name'] for s in unlisted])
        image,labels,_=table(0,RIO)
        reader=marked_board(labels)
        self.assertEqual(reader.read_all(image,[RIO],channel=CHANNELS[0],require_date=True)[0][0],{})
        for wrong_date in [False,True]:
            image,labels,_=table(2,RIO,wrong_date=wrong_date)
            accepted=marked_board(labels).read_all(image,[RIO,LOOK],channel=CHANNELS[2],require_date=True)
            self.assertEqual(len(accepted[0][0]),0 if wrong_date else 7)
            self.assertFalse(accepted[1][0])

    def test_live_reads_a_different_minute_and_keeps_round_and_date(self):
        scheduled=dict(LOOK,Name='LOOK 21',Time='21:30')
        signal=dict(scheduled,Time='21:23')
        for index,channel in enumerate(CHANNELS):
            image,labels,expected=table(index,signal)
            reader=marked_board(labels)
            rows,_=reader.read_all(image,[scheduled],channel=channel,announced=scheduled,live=True)[0]
            self.assertEqual([rows[i][0] for i in sorted(rows)],list(expected),channel)
            other=dict(scheduled,Name='LOOK 19',Time='19:30')
            self.assertFalse(reader.read_all(image,[other],channel=channel,announced=scheduled,live=True)[0][0])
        old,labels,_=table(2,signal,wrong_date=True)
        self.assertFalse(marked_board(labels).read_all(
            old,[scheduled],channel=CHANNELS[2],announced=scheduled,live=True)[0][0])
        image,labels,expected=table(2,dict(RIO,Time='29:99'))
        rows,_=marked_board(labels).read_all(image,[RIO],channel=CHANNELS[2],live=True,require_date=True)[0]
        self.assertEqual([rows[i][0] for i in sorted(rows)],list(expected))

    def test_low_confidence_conflicting_printed_date_is_not_inferred_from_live(self):
        values=[('LOOK 09:20',.99)]
        for number in NUMBERS:
            values.extend(((number,.99),(str(animal(number)),.99)))
        accepted,_=Board.decode(values+[('',0)],LOOK,2,LOOK,live=True)
        self.assertEqual([accepted[i][0] for i in sorted(accepted)],list(NUMBERS))
        self.assertFalse(Board.decode(values+[('22/12/2026',.79)],LOOK,2,LOOK,live=True)[0])
        self.assertFalse(Board.decode(values+[('31/02/2026',.79)],LOOK,2,LOOK,live=True)[0])
        self.assertFalse(Board.decode(values+[('',0)],LOOK,2,None,live=True,require_date=True)[0])

    def test_live_can_read_the_second_table_using_the_visible_primary_and_dated_title(self):
        ptn=dict(RIO,Name='PTN',Time='19:30')
        look=dict(LOOK,Name='LOOK 19',Time='19:20')
        left=[('PTN19:30',.99)]+[(v,.99) for n in NUMBERS for v in (n,str(animal(n)))]
        look_numbers=NUMBERS[1:6]+NUMBERS[:1]+NUMBERS[6:]
        right=[('LOOK19:20',.99)]+[(v,.99) for n in look_numbers for v in (n,str(animal(n)))]
        reader=Board.__new__(Board)
        def scan(frame,layout,*args):
            return right+[('',0),('',0)] if layout is PAIRED[0] else frame+[('',0)]
        reader.scan=scan
        actual=reader.read_all(left,[ptn,look],channel=CHANNELS[0],announced=ptn,live=True)
        self.assertEqual([actual[0][0][i][0] for i in range(1,8)],list(NUMBERS))
        self.assertEqual([actual[1][0][i][0] for i in range(1,8)],list(look_numbers))
        no_primary=[('',0)]+left[1:]
        self.assertFalse(reader.read_all(no_primary,[ptn,look],channel=CHANNELS[0],
                                         announced=ptn,live=True)[1][0])

    def test_felicidade_wide_board_keeps_each_position_on_both_tables(self):
        look=dict(LOOK,Name='LOOK 21',Time='21:30')
        cor=dict(RIO,Name='COR',Time='21:30')
        for slot in (look,cor):
            shown=dict(slot,Time='21:23') if slot==look else slot
            image,labels,expected=table(2,shown,felicidade_larga=True)
            readings=marked_board(labels).read_all(image,[look,cor],channel=CHANNELS[2],live=True,require_date=True)
            for candidate,(rows,_) in zip((look,cor),readings):
                self.assertEqual([rows[i][0] for i in sorted(rows)],list(expected) if candidate==slot else [])

    def test_retry_only_reads_uncertain_header_and_group(self):
        values=[('LOOK 09:20',.79)]+[(text,.99) for n in NUMBERS for text in (n,str(animal(n)))]
        values.append(('23/12/2026',.99))
        values[4]=(values[4][0],.79)
        cells=Mock()
        cells.retry.side_effect=[{0:('LOOK 09:20',.99)},{4:(values[4][0],.99)}]
        cells.fallback.return_value={}
        reader=Board.__new__(Board)
        rows,detail=reader.reread(cells,range(len(values)),values,LOOK,2,require_date=True,live=True)
        self.assertEqual(cells.retry.call_args_list,[call([0,15]),call([4])])
        self.assertEqual([rows[i][0] for i in sorted(rows)],list(NUMBERS))
        self.assertIn('releitura',detail)
        verifier=Verify(LOOK['Name'])
        self.assertFalse(list(verifier.video(rows,0)))
        self.assertFalse(list(verifier.video(rows,1)))
        self.assertEqual([n for _,n,_ in verifier.video(rows,2)],list(NUMBERS))
        cells.reset_mock()
        values[15]=('22/12/2026',.79)
        self.assertFalse(reader.reread(cells,range(len(values)),values,LOOK,2,LOOK,live=True)[0])
        cells.retry.assert_not_called()
        cells.fallback.assert_not_called()

    def test_tesseract_can_fill_one_missing_field_and_must_agree_with_the_group(self):
        values=[('LOOK 09:20 23/12/2026',.99)]+[(text,.99) for n in NUMBERS for text in (n,str(animal(n)))]
        values[1]=('',0)
        values[3:5]=[('',0),('',0)]
        cells=Mock()
        cells.retry.return_value={}
        cells.fallback.return_value={1:('0194',.90)}
        reader=Board.__new__(Board)
        rows,_=reader.reread(cells,range(len(values)),values,LOOK,1,live=True)
        cells.fallback.assert_called_once_with([1])
        self.assertEqual(rows[1],('0194',.90))
        self.assertNotIn(2,rows)
        self.assertNotIn(1,[p for p,_,_ in Verify(LOOK['Name']).video(rows,0)])
        cells.fallback.return_value={1:('0184',.90)}
        rows,_=reader.reread(cells,range(len(values)),values,LOOK,1,live=True)
        self.assertNotIn(1,rows)

    def test_tesseract_batch_keeps_blank_cells_in_order(self):
        images=[np.full((40,90),255,dtype=np.uint8) for _ in range(3)]
        with patch('ocr_retry.subprocess.run') as run:
            run.return_value.stdout=b'0194\n\f\f0001\n'
            self.assertEqual([value for value,_ in recognize_digits('tesseract',images)],['0194','','0001'])
            self.assertGreaterEqual(run.call_args.kwargs['timeout'], 1.5)
            run.return_value.stdout=b'0194\n\f0001\n'
            self.assertFalse(recognize_digits('tesseract',images))

    def test_xerifao_keeps_rio_and_look_in_their_own_columns(self):
        pt=dict(RIO,Name='PT',Time='14:20')
        look=dict(LOOK,Name='LOOK 14',Time='14:20')
        left,labels,expected=table(5,pt)
        right,right_labels,_=table(5,look)
        first_marker=min(right_labels)
        right_labels[first_marker+1]='0994'
        right_labels[first_marker+2]=str(animal('0994')).zfill(2)
        for marker,label in right_labels.items():
            right[right==marker]=marker+60
            labels[marker+60]=label
        left[:,450:]=right[:,:450]
        for title,valid in (
            ('RESULTADO LK-GO 14:23 23/12/2026',True),
            ('LK-G0IAS 14:23 23/12/2026',True),
            ('LK-GO 16:23 23/12/2026',False),
            ('LK-GO 14:23 24/12/2026',False),
            ('LK-GO 14:23',False),
        ):
            with self.subTest(title=title):
                labels[first_marker+60]=title
                (pt_rows,_),(look_rows,_)=marked_board(labels).read_all(
                    left,[pt,look],channel=CHANNELS[5],live=True)
                self.assertEqual([pt_rows[i][0] for i in sorted(pt_rows)],list(expected))
                self.assertEqual([look_rows[i][0] for i in sorted(look_rows)],['0994',*expected[1:]] if valid else [])

    def test_xerifao_reads_final_sixth_prize_when_the_header_border_interferes(self):
        border = np.array([200, 0, 140], dtype=np.uint8)
        for wrong_day in (False, True):
            with self.subTest(wrong_day=wrong_day):
                frame, labels, expected = table(5, RIO, wrong_date=wrong_day)
                frame[84:131, 55:93] = border
                reader = marked_board(labels)
                predict = reader.predict

                def recognize(images, batch_size):
                    return [
                        ('PPT 09:20 0/01/02', .67)
                        if label.startswith('PPT') and np.any(np.all(image == border, axis=2))
                        else (label, score)
                        for image, (label, score) in zip(images, predict(images, batch_size))
                    ]

                reader.predict = recognize
                (rows, _), = reader.read_all(frame, [RIO], channel=CHANNELS[5], live=True)
                published = [number for _, number, _ in Verify(RIO['Name']).video(rows, 0)]
                self.assertEqual(published, [] if wrong_day else list(expected))

    def test_silent_visual_confirmation_does_not_count_duplicate_frames(self):
        check=Verify(RIO['Name'])
        sample={1:('0194',.92)}
        self.assertFalse(list(check.video(sample,0)))
        self.assertFalse(list(check.video(sample,0)))
        self.assertFalse(list(check.video(sample,1)))
        self.assertEqual(list(check.video(sample,2)),[(1,'0194','OCR em 3 quadros')])
        check=Verify(RIO['Name'])
        self.assertFalse(list(check.video(sample,0)))
        self.assertFalse(list(check.video({1:('0100',.92)},1)))
        self.assertFalse(list(check.video(sample,2)))
        self.assertFalse(list(check.video(sample,3)))
        self.assertEqual(list(check.video(sample,4)),[(1,'0194','OCR em 3 quadros')])
        self.assertFalse(list(Verify(RIO['Name']).video({1:('0001',.84)},1)))

    def test_sixth_prize_waits_for_complete_sum_and_never_invents_a_value(self):
        check=Verify(RIO['Name'])
        self.assertEqual(list(check.video({1:('8230',.99),6:('8230',.99)},0)),[(1,'8230','OCR')])
        rows={i:(n,.99) for i,n in enumerate(('8230','7369','8941','0570','6896','8239','646'),1)}
        self.assertNotIn(6,[p for p,_,_ in check.video(rows,1)])
        rows[6]=('2006',.99)
        self.assertEqual(list(check.video(rows,2)),[(6,'2006','OCR')])
        self.assertFalse(list(check.video(rows,3)))
        del rows[6]
        self.assertFalse(list(check.video(rows,4)))

    def test_late_voice_requires_the_same_number_at_the_same_position(self):
        for name in ("PPT", "LOOK 11", "FEDERAL"):
            for current in ({1:("4321",.99)}, {1:("4321",.84)}, {2:("4321",.84)}):
                with self.subTest(name=name,current=current):
                    check=Verify(name)
                    self.assertFalse(list(check.video({1:("1432",.84)},1)))
                    hits=list(check.video(current,2))
                    self.assertFalse(list(check.speech({"1432"},1.5)))
                    hits.extend(check.speech({"4321"},1.5))
                    self.assertEqual([(i,n) for i,n,_ in hits],[(next(iter(current)),"4321")])

    def test_late_voice_cannot_confirm_an_outdated_sixth_prize(self):
        first={i:(n,.99) for i,n in enumerate(('8230','7369','8941','0570','6896'),1)}
        updated={**first,5:('6897',.99)}
        for current in (updated,{**updated,6:('2007',.85)}):
            with self.subTest(current=current):
                check=Verify(RIO['Name'])
                self.assertEqual(len(list(check.video({**first,6:('2006',.85)},0))),5)
                self.assertEqual(list(check.video(current,1)),[(5,'6897','OCR')])
                self.assertFalse(list(check.speech({'2006'},0)))
                if 6 in current:
                    self.assertEqual(list(check.speech({'2007'},1)),[(6,'2007','OCR + voz')])

    def test_seventh_needs_the_matching_reading_even_with_speech_and_retries(self):
        for name in ('PPT','PTM','PT','PTV','PTN','COR','LOOK 11'):
            with self.subTest(name=name):
                v=Verify(name)
                partial={1:('3210',.99),7:('115',.99)}
                self.assertEqual(list(v.video(partial,0)),[(1,'3210','OCR')])
                self.assertNotIn(7,[p for p,_,_ in v.video({**partial,2:('36',.99)},1)])
                self.assertFalse(list(v.speech({'115'},1)))
                full={1:('3210',.99),2:('3736',.99)}
                self.assertEqual(list(v.video(full,2)),[(2,'3736','OCR')])
                self.assertFalse(list(v.video({**full,7:('115',.99)},3)))
                self.assertFalse(list(v.video({**full,7:('992',.85)},4)))
                self.assertFalse(list(v.video(partial,5)))
                self.assertFalse(list(v.speech({'992'},5)))
                self.assertEqual(list(v.video({**full,7:('992',.99)},6)),[(7,'992','OCR')])
                self.assertFalse(list(v.video({**full,7:('992',.99)},7)))
        self.assertEqual(list(Verify('FEDERAL').video({7:('822',.99)},0)),[(7,'822','OCR')])
        look=Verify('LOOK 09')
        rows={1:('0194',.99),2:('0100',.99),7:('019',.92)}
        self.assertEqual(len(list(look.video(rows,0))),2)
        self.assertFalse(list(look.video(rows,1)))
        self.assertEqual(list(look.video(rows,2)),[(7,'019','OCR em 3 quadros')])

    def test_seventh_retries_if_central_was_missing_the_pair(self):
        slot=dict(RIO,Name='PTM')
        verifier=Verify(slot['Name'])
        rows={1:('3210',.99),2:('3736',.99),7:('992',.99)}
        with patch.object(main,'state',{'results':[]}),patch.object(main,'store',side_effect=[True,True,None,True]) as submit:
            def send(pts):
                return main.publish(CHANNELS[5],slot,verifier,list(verifier.video(rows,pts)))
            self.assertEqual([p for p,_,_ in send(0)],[1,2])
            self.assertEqual(send(1),[(7,'992','OCR')])
            self.assertEqual(send(2),[])
            self.assertEqual(submit.call_count,4)

    def test_ptm_waits_for_the_second_number_before_sending_the_seventh(self):
        # PTM de 28/12. A tabela exibiu 115 antes de terminar o segundo prêmio.
        ptm=dict(RIO,Name='PTM',Time='11:20',Day='2026-12-28')
        channel=CHANNELS[5]
        snapshot={'day':ptm['Day'],'slots':[ptm], 'results':[],
                  'prefs':{'Running':True,'Channel':channel,'Crop':None,'Voice':False}}
        partial={1:('3210',.99),7:('115',.99)}
        stale={**partial,2:('3736',.99)}
        final={**stale,7:('992',.99)}
        frames=[partial,partial,stale,final,final]
        reader=Mock()
        def read(frame,slots,*args,on_read=None,**kwargs):
            reading=(frame,'PTM')
            if on_read is not None:on_read(slots[0],reading)
            return [reading]
        reader.read_all.side_effect=read
        def feed(media,video,audio,stop,*,com_audio,finished,notify,preview=None,preview_file=None):
            for index,frame in enumerate(frames):
                video.put((frame,index,time.monotonic()),timeout=3)
            finished.set()
        for archive in (False,True):
            with self.subTest(archive=archive), patch.object(main,'state',snapshot), \
                 patch.object(main,'board',reader,create=True), patch.object(main,'feed',feed), \
                 patch.object(main,'report',return_value=snapshot),patch.object(main,'send',return_value=snapshot) as send, \
                 patch.object(main.time,'time',return_value=main.slot_time(ptm)+1):
                if archive:
                    main.recover_recording(channel,ptm,channel,frames)
                else:
                    main.monitor(Midia('fixture',()),channel,ptm,channel)
                sent=[v.kwargs['Result'] for v in send.call_args_list]
                self.assertEqual([(r['Prize'],r['Number']) for r in sent],[(1,'3210'),(2,'3736'),(7,'992')])
                self.assertTrue(all(r['Origin']==('Arquivo do canal' if archive else 'OCR') for r in sent))

    def test_live_and_archived_results_use_same_reader_and_retry_publication(self):
        image,labels,expected=table(2,RIO)
        kind=CHANNELS[2]
        snapshot={'day':DAY,'slots':[RIO,LOOK], 'results':[],
                  'prefs':{'Running':True,'Channel':kind,'Crop':None,'Voice':False}}
        audio_options=[]
        def feed(media,video,audio,stop,*,com_audio,finished,notify,preview=None,preview_file=None):
            audio_options.append(com_audio)
            if preview is not None:preview(image)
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
            snapshot['results'].clear()
            attempts.clear()
            early=dict(RIO,Time='09:03')
            image,labels,_=table(2,early)
            registrations=[]
            def retry_registration(key,value,**data):
                if key=='youtube':
                    registrations.append(data['PreviewID'])
                    if len(registrations)==1:raise TimeoutError('central ocupada')
                return snapshot
            with patch.object(main,'board',marked_board(labels)), \
                 patch.object(main,'report',side_effect=retry_registration), \
                 patch.object(main.time,'time',return_value=main.slot_time(RIO)-3600):
                main.monitor(Midia('fixture',()),kind,dict(RIO,Video='fixture'),kind,preview_id='live-frame')
            self.assertEqual(audio_options,[False,False])
            self.assertEqual(registrations,['live-frame','live-frame'])
            self.assertEqual([r['Number'] for r in snapshot['results']],list(expected))
            self.assertEqual([r['Prize'] for r in snapshot['results']],list(range(1,8)))

    def test_capture_stays_active_when_input_has_no_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip=Path(tmp)/'sintetico.mkv'
            subprocess.run([config.FFMPEG,'-v','error','-nostdin','-f','lavfi',
                            '-i','testsrc2=size=320x240:rate=12','-t','4','-c:v',
                            'mpeg4','-threads','2','-an',str(clip)],check=True,timeout=20)
            video,audio=queue.Queue(1),queue.Queue(5)
            ended=threading.Event()
            previewed=[]
            main.feed(Midia('fixture',(Entrada(str(clip)),),local=True),video,audio,ended,
                      preview=lambda frame:previewed.append(frame.shape))
            self.assertTrue(ended.is_set())
            self.assertGreaterEqual(len(previewed),1)
            self.assertTrue(all(shape==(240,320,3) for shape in previewed))
            self.assertEqual(video.qsize(),1)
            self.assertTrue(audio.empty())
            self.assertEqual(video.get_nowait()[0].shape,(240,320,3))

    def test_hls_preview_and_ocr_start_at_the_latest_segment(self):
        import av
        from stream_capture import capturar, comando_ffmpeg, entrada_ffmpeg, suporta_repetir_segmento

        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.server.fail_next_segment and self.path.endswith('.ts'):
                    self.server.fail_next_segment = False
                    self.send_error(503)
                    return
                super().do_GET()

        with tempfile.TemporaryDirectory() as tmp:
            playlist = Path(tmp) / 'live.m3u8'
            subprocess.run([config.FFMPEG, '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                            "nullsrc=s=160x90:r=12:d=10,geq=lum='32+20*trunc(T/2)':cb=128:cr=128",
                            '-f', 'lavfi', '-i', 'anullsrc=r=16000:cl=mono', '-shortest', '-c:a', 'aac',
                            '-c:v', 'libx264', '-preset', 'ultrafast', '-threads', '2', '-g', '24',
                            '-sc_threshold', '0', '-f', 'hls', '-hls_time', '2',
                            '-hls_list_size', '0', '-hls_flags', 'omit_endlist', str(playlist)],
                           check=True, timeout=20)
            with ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=tmp)) as server:
                server.fail_next_segment = False
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                address = f'http://127.0.0.1:{server.server_port}/live.m3u8'
                media = Midia('fixture', (Entrada(address, protocolo='m3u8_native'),))
                try:
                    self.assertNotIn('-live_start_index', entrada_ffmpeg(media.entradas[0]))
                    separate = Midia('fixture', (*media.entradas, Entrada(address+'/audio', protocolo='m3u8')))
                    command = comando_ffmpeg(separate)
                    self.assertEqual(command.count('-live_start_index'),2)
                    self.assertEqual(command.count('-threads'),2)
                    self.assertIn('1:a:0?',command)
                    mixed = Midia('fixture', (*media.entradas, Entrada(address+'/audio', protocolo='https')))
                    self.assertEqual(comando_ffmpeg(mixed).count('-live_start_index'),1)
                    levels = []
                    for live_preview,with_audio in ((False,True),(False,False),(True,False)):
                        server.fail_next_segment = suporta_repetir_segmento(config.FFMPEG)
                        started=time.monotonic()
                        first_video=None
                        received_audio=False
                        with closing(capturar(media, threading.Event(), com_audio=with_audio,
                                              previa_hls=live_preview)) as frames:
                            for frame in frames:
                                if isinstance(frame,av.AudioFrame):
                                    received_audio=True
                                if first_video is None and isinstance(frame,av.VideoFrame):
                                    first_video=time.monotonic()-started
                                    levels.append(float(frame.to_ndarray(format='bgr24').mean()))
                                if first_video is not None and (not with_audio or received_audio):
                                    break
                        self.assertIsNotNone(first_video)
                        self.assertFalse(server.fail_next_segment)
                        self.assertLess(first_video,8,'A captura esperou além do segmento mais recente')
                        self.assertEqual(received_audio,with_audio)
                    self.assertGreater(min(levels),100,levels)
                    self.assertLess(max(levels)-min(levels),2,levels)
                finally:
                    server.shutdown()
                    thread.join()

    def test_preview_discards_old_frames_and_resumes_same_source(self):
        import preview

        received = queue.Queue()
        stopped = threading.Event()

        def save(frame):
            received.put(frame)
            return True

        display = preview.Previa(save)
        display.receber('quadro antigo da captura')
        display.receber('quadro atual da captura')
        worker = threading.Thread(target=display.mostrar, args=(stopped,), daemon=True)
        with patch.object(preview, 'VALIDADE_HLS', .6):
            worker.start()
            try:
                self.assertEqual(received.get(timeout=2), 'quadro atual da captura')
                display.hls.append((time.monotonic(), 'quadro mais recente da live'))
                display.novo.set()
                self.assertEqual(received.get(timeout=2), 'quadro mais recente da live')
                display.receber('quadro de reserva da mesma live')
                with self.assertRaises(queue.Empty):
                    received.get(timeout=.1)
                self.assertEqual(received.get(timeout=2), 'quadro de reserva da mesma live')
            finally:
                stopped.set()
                display.novo.set()
                worker.join(timeout=2)

    def test_preview_uses_capture_frames_during_an_hls_gap(self):
        import preview

        received = queue.Queue()
        stopped = threading.Event()

        def save(frame):
            received.put(frame)
            return True

        display = preview.Previa(save)
        display.hls.append((time.monotonic(), 'prévia HLS'))
        display.novo.set()
        worker = threading.Thread(target=display.mostrar, args=(stopped,), daemon=True)
        worker.start()
        try:
            self.assertEqual(received.get(timeout=2), 'prévia HLS')
            # A captura principal continua fornecendo quadros durante a falha da prévia HLS.
            time.sleep(.4)
            display.receber('captura atual')
            self.assertEqual(received.get(timeout=2.4), 'captura atual')
        finally:
            stopped.set()
            display.novo.set()
            worker.join(timeout=2)

    def test_capture_delivers_an_entire_three_second_audio_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip=Path(tmp)/'silencio.mkv'
            subprocess.run([config.FFMPEG,'-v','error','-nostdin','-f','lavfi',
                '-i','testsrc2=size=160x120:rate=8','-f','lavfi','-i','anullsrc=r=16000:cl=mono',
                '-t','4','-c:v','mpeg4','-threads','2','-c:a','pcm_s16le',str(clip)],check=True,timeout=20)
            video,audio=queue.Queue(1),queue.Queue(2)
            done=threading.Event()
            main.feed(Midia('silence',(Entrada(str(clip)),),local=True),video,audio,done,finished=done)
            self.assertTrue(done.is_set())
            block,pts=audio.get_nowait()
            self.assertEqual(block.shape,(48000,))
            self.assertEqual(block.dtype,np.float32)
            self.assertTrue(np.all(block==0))
            self.assertGreaterEqual(pts,0)

    def test_capture_failed_start_signals_finished_without_a_frame(self):
        video,audio=queue.Queue(1),queue.Queue(2)
        stop,finished=threading.Event(),threading.Event()
        notices=[]
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(config,'FFMPEG',str(Path(tmp)/'ffmpeg-inexistente.exe')):
            main.feed(Midia('missing',(Entrada('missing'),),local=True),video,audio,stop,
                      com_audio=False,finished=finished,
                      notify=lambda key,value:notices.append((key,value)))
        self.assertTrue(finished.is_set())
        self.assertTrue(video.empty())
        self.assertTrue(any(key=='youtube' and 'captura' in value.lower() for key,value in notices))

    def test_audio_does_not_mask_missing_video(self):
        from fractions import Fraction
        from io import BytesIO
        import av
        import stream_capture

        killed,stopped=threading.Event(),threading.Event()
        process=Mock(stdout=BytesIO(),stderr=BytesIO())
        process.poll.side_effect=lambda:1 if killed.is_set() else None
        process.wait.return_value=1
        process.kill.side_effect=killed.set
        audio=av.AudioFrame(format='s16',layout='mono',samples=32)
        audio.pts=0
        audio.time_base=Fraction(1,16000)
        container=Mock()
        container.__enter__=Mock(return_value=container)
        container.__exit__=Mock(return_value=False)

        def decode():
            deadline=time.monotonic()+10
            while not killed.wait(.02):
                self.assertLess(time.monotonic(),deadline,'A captura continuou só com áudio.')
                yield audio

        container.decode.side_effect=decode
        with patch.object(av,'open',return_value=container), \
             patch.object(stream_capture,'iniciar_processo',return_value=process), \
             patch.object(stream_capture,'encerrar_processo'), \
             patch.object(stream_capture,'retirar_processo'), \
             patch.object(stream_capture,'TEMPO_PRIMEIRO_QUADRO',.15):
            with self.assertRaises(stream_capture.SinalDeVideoPerdido):
                list(stream_capture.capturar(Midia('fixture',(Entrada('fixture'),)),stopped))
        process.kill.assert_called_once()

    def test_capture_retries_video_when_combined_stream_cannot_open_audio(self):
        import av
        from stream_capture import ErroCaptura

        video,audio=queue.Queue(1),queue.Queue(1)
        stopped,finished=threading.Event(),threading.Event()
        attempts=[]
        frame=av.VideoFrame(16,16,'yuv420p')

        def capture(media,stop,*,com_audio):
            attempts.append(com_audio)
            if com_audio:
                raise ErroCaptura('A faixa de áudio não abriu.')
            yield frame

        with patch.object(main,'capturar',side_effect=capture):
            main.feed_local(Midia('fixture',(Entrada('fixture'),),local=True),video,audio,stopped,
                      finished=finished,notify=lambda *args:None)

        self.assertEqual(attempts,[True,False])
        self.assertEqual(video.get_nowait()[0].shape,(16,16,3))
        self.assertTrue(audio.empty())
        self.assertTrue(finished.is_set())

    def test_capture_recovers_when_video_stops_after_the_first_frame(self):
        from fractions import Fraction
        import av
        from stream_capture import SinalDeVideoPerdido

        frames=queue.Queue(1)
        stop=threading.Event()
        attempts,shapes=[],[]

        def capture(media,stopped,*,com_audio):
            attempts.append(com_audio)
            frame=av.VideoFrame(16,16,'yuv420p')
            frame.time_base=Fraction(1,1)
            frame.pts=100 if com_audio else 0
            yield frame
            if com_audio:raise SinalDeVideoPerdido('Sem novos quadros')

        with patch.object(main,'capturar',side_effect=capture):
            main.feed_local(Midia('fixture',()),frames,queue.Queue(1),stop,
                      notify=Mock(),preview=lambda frame:shapes.append(frame.shape))
        self.assertEqual(attempts,[True,False])
        self.assertEqual(shapes,[(16,16,3)]*2)
        self.assertGreater(frames.get_nowait()[1],12)
        self.assertTrue(stop.is_set())

    def test_live_requests_a_new_address_after_an_active_video_stalls(self):
        import av
        from stream_capture import SinalDeVideoPerdido

        frames, audio = queue.Queue(1), queue.Queue(1)
        stopped, finished = threading.Event(), threading.Event()
        notes = Mock()
        media = Midia('JB_0123-xyz', (Entrada('https://example.test/live.m3u8', protocolo='m3u8'),))
        attempts = []

        def capture(media, stop, *, com_audio):
            attempts.append(com_audio)
            yield av.VideoFrame(16, 16, 'yuv420p')
            raise SinalDeVideoPerdido('Sem novos quadros')

        with patch.object(main, 'capturar', side_effect=capture):
            main.feed_local(media, frames, audio, stopped, finished=finished, notify=notes)

        self.assertEqual(attempts, [True])
        notes.assert_called_with('youtube', 'Reconectando ao mesmo vídeo')
        self.assertTrue(finished.is_set())

    def test_chrome_disregards_uniform_frames_but_keeps_a_static_image(self):
        from io import BytesIO
        from struct import pack
        from types import SimpleNamespace
        import chrome_player
        from stream_capture import EntregaVideoRestrita

        black = np.zeros((180, 320, 3), dtype=np.uint8)
        solid = np.full_like(black, (27, 10, 42))
        visible = black.copy()
        visible[55:100, 35:285] = (75, 40, 15)
        data = BytesIO()
        for image in (black, solid, visible, visible, black):
            ok, encoded = cv2.imencode('.png', image)
            self.assertTrue(ok)
            data.write(pack('<I', encoded.size))
            data.write(encoded.tobytes())
        data.seek(0)
        process = Mock(stdin=BytesIO(), stdout=data)
        captured = []
        with patch.object(chrome_player, 'os', SimpleNamespace(name='nt', environ={})), \
             patch.object(chrome_player.subprocess, 'CREATE_NO_WINDOW', 0, create=True), \
             patch.object(chrome_player.subprocess, 'Popen', return_value=process), \
             self.assertRaises(EntregaVideoRestrita):
            for frame in chrome_player.capturar_chrome('JB_0123-xyz', threading.Event()):
                captured.append(frame.to_ndarray(format='bgr24'))
        self.assertEqual(len(captured), 2)
        for frame in captured:
            np.testing.assert_array_equal(frame, visible)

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
                check=Verify(slot['Name'])
                accepted=[value for pts in (0,1,2) for _,value,_ in check.video(rows,pts)]
                assert len(accepted)==7 and set(accepted)==set(expected), (channel,slot['Name'],rows)
                print(f'{channel} · {slot["Name"]} · 7/7 OCR nativo',flush=True)
        image,_,_=table(5,FED,model=True,wrong_date=True)
        assert not reader.read(image,FED,channel=CHANNELS[5],announced=FED)[0]
        print('Data de outra rodada rejeitada pelo OCR nativo',flush=True)
        slot=dict(LOOK,Name='LOOK 21',Time='21:30')
        image,_,expected=table(2,dict(slot,Time='21:23'),model=True)
        rows,msg=reader.read_all(image,[slot],channel=CHANNELS[2],announced=slot,live=True)[0]
        assert [rows[i][0] for i in sorted(rows)]==list(expected), (msg,rows)
        print('LOOK 21:23 lida em 7/7 com a agenda 21:30',flush=True)
        for slot in (dict(LOOK,Name='LOOK 21',Time='21:23'),dict(RIO,Name='COR',Time='21:30')):
            image,_,expected=table(2,slot,model=True,felicidade_larga=True)
            rows,msg=reader.read_all(image,[slot],channel=CHANNELS[2],live=True,require_date=True)[0]
            assert [rows[i][0] for i in sorted(rows)]==list(expected), (msg,rows)
            print(f'CanalFelicidadeJB · quadro largo · {slot["Name"]} · 7/7',flush=True)
        image,_=jb_novo(model=True)
        both=reader.read_all(image,JB_SLOTS,channel=CHANNELS[4],announced=JB_SLOTS[0],live=True)
        for index,(rows,msg) in enumerate(both):
            found=[rows[i][0] for i in sorted(rows)]
            assert found==list((NUMBERS,JB_RIGHT)[index]),(index,found,msg)
        print('JB Palpites · Coruja 21h30 e LOOK 21h20 · 14/14 nos dois recortes',flush=True)
        image,_=bom_compact(model=True)
        both=reader.read_all(image,BOM_COMPACT_SLOTS,channel=CHANNELS[0],announced=BOM_COMPACT_SLOTS[0],live=True)
        for (rows,msg),numbers in zip(both,(NUMBERS,JB_RIGHT),strict=True):
            found=[rows[i][0] for i in sorted(rows)]
            assert found==list(numbers),(msg,found)
        print('Bom Palpite · quadro compacto PT e LOOK · 14/14 nos dois recortes',flush=True)
        from PIL import Image
        from palpites_ocr import LocalReader, pdf_text, run as read_guess_file

        image=np.full((420,750,3),255,dtype=np.uint8)
        expected=['0784','087','GRUPO 22']
        for row,line in enumerate(expected):
            cv2.putText(image,line,(36,95+row*105),cv2.FONT_HERSHEY_SIMPLEX,1.5,(0,0,0),3,cv2.LINE_AA)
        local=LocalReader()
        local.board=reader
        with tempfile.TemporaryDirectory() as tmp:
            scanned=Path(tmp)/'palpites-digitalizados.pdf'
            Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)).save(scanned)
            for ext,mime in [('png','image/png'),('jpg','image/jpeg'),('webp','image/webp')]:
                photo=Path(tmp)/('palpites.'+ext)
                cv2.imwrite(str(photo),image)
                with patch('palpites_ocr.LocalReader',return_value=local):
                    output=read_guess_file(str(Path(__file__).resolve().parents[1]/'motor'),str(photo),mime)
                assert output.upper().splitlines()==expected, (ext,output)
            output=pdf_text(str(scanned),local)
            assert output.upper().splitlines()==expected, output
        print('Meus Palpites · OCR local de foto e PDF digitalizado',flush=True)


def native_tesseract(bundle):
    import ocr_retry

    expected=['0194','732','0001','4186']
    crops=[]
    for number in expected:
        image=np.full((83,206,3),255,dtype=np.uint8)
        cv2.putText(image,number,(16,60),cv2.FONT_HERSHEY_SIMPLEX,1.9,(0,0,0),3,cv2.LINE_AA)
        crops.append(ocr_retry.prepare_crop(image))
    with patch.object(ocr_retry,'PORTABLE_TESSERACT',Path(bundle).resolve()):
        exe=ocr_retry.find_tesseract()
        assert exe==str(Path(bundle).resolve()/'tesseract.exe'),exe
        detected=[number for number,_ in recognize_digits(exe,crops)]
    assert detected==expected,detected
    print('Tesseract portátil · 4/4 células reconhecidas com zeros à esquerda',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--real',action='store_true')
    parser.add_argument('--model-dir')
    parser.add_argument('--tesseract-dir')
    args=parser.parse_args()
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(OCRTests))
    if not result.wasSuccessful():sys.exit(1)
    if args.tesseract_dir:native_tesseract(args.tesseract_dir)
    if args.real:native(args.model_dir)
