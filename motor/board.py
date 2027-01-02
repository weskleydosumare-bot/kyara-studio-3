"""Leitura por quadro e posição. Coordenadas relativas a 480 × 270."""
import config,re,threading,time
from collections import deque
from ocr_retry import CellReader, CropReads, find_tesseract, recognize_digits
# cabeçalho, coluna número, coluna grupo, centros das sete linhas, meia-altura
LAYOUTS={
  0: ((96,14,153,27),(44,87),(98,119),[76,99,122,145,167,190,213],9),
  1: ((99,10,370,36),(122,172),(178,216),[55,87,119,151,183,215,247],12),
  2: ((194,16,302,32),(156,212),(219,239),[79,101,123,145,167,187,204],8),
  3: ((14,63,219,81),(29,70),(75,102),[94,116,137,159,180,202,223],9),
  4: ((40,38,204,53),(71,120),(126,149),[73,98,123,148,173,198,223],10)
}
PAIRED={
  0: ((318,14,398,27),(275,319),(329,350),LAYOUTS[0][3],9),
  3: ((259,63,465,81),(277,315),(320,348),LAYOUTS[3][3],9),
  4: ((266,38,450,53),(307,355),(362,386),[73,98,123,148,173,198,225],10)
}

# O quadro compacto do Bom Palpite começa a primeira fileira logo
# abaixo da faixa azul das colunas. As linhas do quadro antigo ficam mais baixas.
BOM_COMPACT_CENTERS=(57,81,106,130,154,178,202)
BOM_COMPACT_RIO=((85,16,160,30),(39,81),(92,115),BOM_COMPACT_CENTERS,9)
BOM_COMPACT_LOOK=((318,16,400,30),(278,322),(332,355),BOM_COMPACT_CENTERS,9)
BOM_COMPACT_SHORT_RIO=(104,16,144,30)
BOM_COMPACT_SHORT_LOOK=(335,16,384,30)


def bom_compact_table(frame):
    if getattr(frame,'ndim',0)!=3 or not frame.size:return False
    import cv2
    small=cv2.resize(frame,(480,270),interpolation=cv2.INTER_AREA)
    for left,right,title_color,other_color in ((16,82,1,2),(253,317,2,1)):
        title=small[15:25,left:right].mean(axis=(0,1))
        blue,green,red=small[35:43,left:right].mean(axis=(0,1))
        cells=small[46:50,left:right]
        if (title[title_color]-title[other_color]<45 or min(blue,green)-red<24
                or (cells.min(axis=2)>175).mean()<.65):
            return False
    return True


# Dupla com sete fileiras brancas, abaixo da faixa do JB Palpites.
# A altura da primeira fileira é diferente da gravação da Federal de 23/12.
JB_CENTERS=(80,104,127,151,175,198,222)
JB_RIO=((13,45,231,64),(69,122),(125,151),JB_CENTERS,10)
JB_LOOK=((251,45,463,64),(304,355),(358,384),JB_CENTERS,10)


def jb_double_table(frame):
    """Detecta as duas margens brancas e os separadores sem ler prêmios."""
    if getattr(frame,'ndim',0)!=3 or not frame.size:return False
    import cv2
    small=cv2.resize(frame,(480,270),interpolation=cv2.INTER_AREA)
    bright=small.min(axis=2)>190
    for left,right in ((14,230),(251,463)):
        side=bright[:,left:right]
        if (side[45:48].mean()<.78 or side[61:64].mean()<.78 or
                side[66:69].mean()>.28 or side[91:93].mean()>.28):
            return False
    return True


# O quadro largo do CanalFelicidadeJB usa um cabeçalho e linhas mais baixos.
FELICIDADE_QUADRO_LARGO=((173,18,347,38),(161,217),(221,249),
                       [84,106,128,150,172,191,209],9)
FELICIDADE_DATA_LARGA=(294,43,347,58)

# Recortes do cabeçalho do Xerifão nas coordenadas de 900 × 506. O recorte
# interno evita a borda colorida da faixa que prejudica a leitura da data.
XERIFAO_HEADINGS=((55,87,415,119),(55,90,415,122),(55,98,415,130),(101,90,390,114))

# Recortes da Federal de 23/12. Independem dos novos layouts de Rio e LOOK.
FEDERAL={
    **LAYOUTS,
    0: ((77,14,171,27),*LAYOUTS[0][1:]),
    2: ((126,6,368,32),(151,209),(212,243),[76,100,123,146,169,190,207],9),
    4: ((32,37,212,54),*LAYOUTS[4][1:]),
}

def with_federal_time(heading,slot):
    if slot['Name']=='FEDERAL' and re.fullmatch(
            r'\s*(?:LOTERIA\s+)?FEDERAL\s+\d{1,2}/\d{1,2}/(?:20)?\d\d\s*',heading,re.I):
        return heading+' '+slot['Time']
    return heading

def live_identity(heading,known_name=''):
    """Identifica a rodada no quadro. A hora só diferencia as rodadas da LOOK."""
    from channel import DATE,SLOT,TIME,parse
    dates=DATE.findall(heading)
    names=SLOT.findall(heading)
    if len(dates)!=1 or len(names)!=1:return
    time=TIME.search(heading)
    stamp=DATE.search(heading)[0]
    dated=parse('PT 12:00'+(' PM ' if time and time[3] else ' ')+stamp)
    if not dated:return
    name=names[0].upper()
    if name.startswith('COR'):name='COR'
    if name=='LOOK':
        hour=int(time[1]) if time else -1
        if time and time[3] and 1<=hour<=12:
            hour=hour%12+(12 if time[3].upper()=='PM' else 0)
        if 0<=hour<24:
            name=f'LOOK {hour:02d}'
        elif known_name.startswith('LOOK '):
            name=known_name
        else:return
    return name,dated['Day']

def animal(number): return ((int(number[-2:]) or 100)-1)//4+1


def trim_header(image):
    """Remove apenas margens quase uniformes antes de reconhecer a linha do cabeçalho."""
    import numpy as np
    if not image.size:return image
    edge=np.concatenate((image[0],image[-1],image[:,0],image[:,-1])).astype(np.int16)
    background=np.median(edge,axis=0).astype(np.int16)
    if np.mean(np.max(np.abs(edge-background),axis=1)>24)>.10:return image
    contrast=np.max(np.abs(image.astype(np.int16)-background),axis=2)
    ys,xs=np.where(contrast>55)
    if len(xs)<16:return image
    height=int(ys.max()-ys.min()+1)
    if height<5 or xs.max()-xs.min()<5:return image
    py,px=min(3,max(2,height//4)),min(8,max(4,height//2))
    return image[max(0,ys.min()-py):ys.max()+py+1,max(0,xs.min()-px):xs.max()+px+1]


def combine_rows(slot, readings, *, confirm_confidence=False):
    """Preenche lacunas entre recortes da mesma tabela e descarta ambiguidades."""
    result, ambiguous = {}, set()
    reread = False
    message = 'Aguardando cabeçalho de '+slot['Name']
    for rows, detail in readings:
        reread = reread or bool(rows and detail.endswith(' · releitura'))
        if not detail.startswith('Aguardando cabeçalho') or message.startswith('Aguardando cabeçalho'):
            message = detail
        for prize, candidate in rows.items():
            if prize in ambiguous:
                continue
            previous = result.get(prize)
            if previous and previous[0] != candidate[0]:
                del result[prize]
                ambiguous.add(prize)
            elif not previous or candidate[1] > previous[1]:
                result[prize] = candidate
        if len(result) == 7 and (not confirm_confidence or all(score >= .90 for _,score in result.values())):
            break
    if result or ambiguous:
        message = f"{slot['Name']} · {len(result)}/7"
        if ambiguous:
            message += ' · posições ambíguas'
        if reread:
            message += ' · releitura'
    return result, message


class Board:
    def __init__(self):
        from paddleocr import TextRecognition
        self.load=lambda fast:TextRecognition(model_name=config.MODELO_OCR_LEITURA,device='cpu',enable_mkldnn=fast,cpu_threads=2)
        self.fast=True
        try:self.reader=self.load(True)
        except (RuntimeError,ValueError,NotImplementedError):
            self.fast=False
            self.reader=self.load(False)
        self.lock=threading.Lock()
        self.tesseract=find_tesseract()
        self.cells=CellReader(lambda boxes,batch:self.predict(boxes,batch),confidence=config.CONFIANCA_OCR_ALTA)

    def predict_cells(self,boxes,batch_size,numeric):
        cache=getattr(self,'cells',None)
        return cache(boxes,batch_size,numeric=numeric) if cache is not None else self.predict(boxes,batch_size)

    @staticmethod
    def cropped(frame,crop):
        if crop and any(crop):
            x,y,w,h=crop
            H,W=frame.shape[:2]
            frame=frame[round(y*H):round((y+h)*H),round(x*W):round((x+w)*W)]
        return frame

    def boxes(self,frame,layout,crop=None,dy=0,extra=()):
        import cv2
        im=cv2.resize(self.cropped(frame,crop),(1440,810),interpolation=cv2.INTER_CUBIC)
        (a,b,c,d),n,g,centers,r=layout
        boxes=[trim_header(im[b*3:d*3,a*3:c*3])]
        for y in centers:
            for l,u in (n,g):
                boxes.append(im[(y+dy-r)*3:(y+dy+r)*3,l*3:u*3])
        for x1,y1,x2,y2 in extra:
            boxes.append(im[y1*3:y2*3,x1*3:x2*3])
        return boxes

    def scan(self,frame,layout,crop=None,dy=0,extra=()):
        boxes=self.boxes(frame,layout,crop,dy,extra)
        return self.predict_cells(boxes,len(boxes),range(1,15))

    def predict(self,boxes,batch_size):
        if not boxes:return []
        # Cabeçalhos largos não devem aumentar o preenchimento de todo o lote
        # de dígitos. Lotes pequenos também liberam o controle ao OBS entre
        # chamadas nativas que podem reter o interpretador no Windows.
        order=sorted(range(len(boxes)),key=lambda i:boxes[i].shape[1]/max(1,boxes[i].shape[0]))
        size=max(1,min(4,batch_size))
        def infer():
            out=[None]*len(boxes)
            for start in range(0,len(order),size):
                ids=order[start:start+size]
                values=list(self.reader.predict([boxes[i] for i in ids],batch_size=len(ids)))
                for index,value in zip(ids,values):out[index]=value
                time.sleep(0)
            return out
        with self.lock:
            try:out=infer()
            except (RuntimeError,ValueError,NotImplementedError):
                if not self.fast:raise
                self.fast=False
                self.reader=self.load(False)
                out=infer()
        return [(x['rec_text'].strip(),round(float(x['rec_score']),4)) for x in out]

    def sixth_boxes(self,frame,crop,right=False):
        import cv2
        im=cv2.resize(self.cropped(frame,crop),(900,506),interpolation=cv2.INTER_CUBIC)
        x=450 if right else 0
        boxes=[trim_header(im[top:bottom,left+x:right_edge+x])
               for left,top,right_edge,bottom in XERIFAO_HEADINGS]
        for offset in (0,5,10):
            for row in range(7):
                mid=164+round(row*49.5)+offset
                boxes.extend([im[mid-20:mid+20,84+x:208+x],im[mid-20:mid+20,217+x:260+x]])
        return boxes

    def scan_sixth(self,frame,crop,right=False):
        boxes=self.sixth_boxes(frame,crop,right)
        return self.predict_cells(boxes,15,range(len(XERIFAO_HEADINGS),len(boxes)))

    @staticmethod
    def sixth_title(title):
        return re.sub(r'\bLK\s*[-–]?\s*G[O0](?:[I1][ÁA]S)?\b','LOOK',title,flags=re.I)

    @staticmethod
    def sixth_headers(values,slot,*,live=False):
        from channel import parse
        heads=[]
        inner_index=len(XERIFAO_HEADINGS)-1
        for index,(title,score) in enumerate(values[:len(XERIFAO_HEADINGS)]):
            inner=index==inner_index
            # Títulos longos podem ter o ano cortado no recorte interno.
            if inner and heads:break
            if score<.86:continue
            title=Board.sixth_title(title)
            if live:
                identity=live_identity(title)
                expected=(slot['Name'],slot['Day'])
            else:
                title=with_federal_time(title,slot)
                parsed=parse(title)
                identity=(parsed['Name'],parsed['Day'],parsed['Time']) if parsed else None
                expected=(slot['Name'],slot['Day'],slot['Time'])
            if not identity:continue
            if identity!=expected:
                if inner:continue
                return [],'Cabeçalhos divergentes'
            heads.append((title,score))
        return heads, '' if heads else 'Aguardando cabeçalho de '+slot['Name']

    @staticmethod
    def sixth(values,slot,*,live=False):
        heads,detail=Board.sixth_headers(values,slot,live=live)
        if not heads:return {},detail
        rows,_=Board.sixth_positions(values,slot,heads[0],live=live)
        return rows,f"{slot['Name']} · {len(rows)}/7"

    @staticmethod
    def sixth_positions(values,slot,heading,*,live):
        variants={}
        for start in range(len(XERIFAO_HEADINGS),len(values),14):
            rows,_=Board.decode([heading]+values[start:start+14],slot,5,live=live)
            for i,(n,conf) in rows.items():
                scores=variants.setdefault(i,{})
                scores[n]=max(conf,scores.get(n,0))
        rows={i:next(iter(scores.items())) for i,scores in variants.items() if len(scores)==1}
        return rows,variants.keys()-rows.keys()

    def read_sixth(self,frame,slots,crops,reserve,*,live,on_read=None):
        scanned={}
        headings=range(len(XERIFAO_HEADINGS))
        middle=range(headings.stop+14,headings.stop+28)

        def attempts(slot):
            passes=[]
            for right in ((True,False) if slot['Name'].startswith('LOOK ') else (False,)):
                for area in crops:
                    key=(right,tuple(area) if area is not None else None)
                    if key not in scanned:
                        raw=self.scan_sixth(frame,area,True) if right else self.scan_sixth(frame,area)
                        images=lambda area=area,right=right:self.sixth_boxes(frame,area,right)
                        scanned[key]=CropReads(raw,images,self.predict,reserve,numeric=range(headings.stop,len(raw)))
                    cells=scanned[key]
                    passes.append(cells)
                    yield self.sixth(cells.raw,slot,live=live)
            if not hasattr(frame,'shape'):return
            for cells in passes:
                heads,detail=self.sixth_headers(cells.raw,slot,live=live)
                recovered=not heads
                if recovered:
                    if detail=='Cabeçalhos divergentes' or not all(
                        self.can_retry_header([self.sixth_title(cells.raw[i][0])],slot,live=live)
                        for i in headings[:-1]
                    ):
                        continue
                    if not any(number_text(cells.raw[i][0],p,slot['Name']=='FEDERAL')
                               for p,i in enumerate(middle[::2],1)):
                        continue
                    processed=cells.retry(headings)
                    heads,_=self.sixth_headers([processed.get(i,cells.raw[i]) for i in headings],slot,live=live)
                    if not heads:continue
                _,ambiguous=self.sixth_positions(cells.raw,slot,heads[0],live=live)
                yield self.reread(cells,(0,*middle),[heads[0],*cells.raw[middle.start:middle.stop]],slot,5,
                                  live=live,header_recovered=recovered,excluded=ambiguous)
        readings=[]
        for slot in slots:
            reading=combine_rows(slot,attempts(slot),confirm_confidence=True)
            readings.append(reading)
            if on_read is not None:on_read(slot,reading)
        return readings

    def read(self,frame,slot,crop=None,channel=None,announced=None):
        return self.read_all(frame,[slot],crop,channel,announced)[0]

    def read_all(self,frame,slots,crop=None,channel=None,announced=None,*,require_date=False,live=False,on_read=None):
        """Entrega cada tabela validada antes de examinar as outras do quadro."""
        from channel import CHANNELS
        k=CHANNELS.index(channel or CHANNELS[0])
        if not slots:return []
        crops=[crop,None] if crop and any(crop) else [None]
        tesseract=getattr(self,'tesseract',None)
        calls=0
        def reserve(images):
            nonlocal calls
            if not tesseract or calls>=2:return []
            calls+=1
            return recognize_digits(tesseract,images)

        if k==5:
            return self.read_sixth(frame,slots,crops,reserve,live=live,on_read=on_read)
        bom_compact=k==0 and bom_compact_table(frame)
        jb=k==4 and jb_double_table(frame)
        scanned={}
        def scan(layout,area,extra):
            head,n,g,centers,radius=layout
            key=(head,n,g,tuple(centers),radius,tuple(area) if area is not None else None,extra)
            if key not in scanned:
                raw=self.scan(frame,layout,area,0,extra) if extra else self.scan(frame,layout,area)
                scanned[key]=CropReads(raw,lambda:self.boxes(frame,layout,area,0,extra),self.predict,reserve,numeric=range(1,15))
            return scanned[key]

        def read_slot(slot,*,same_frame=False):
            federal=slot['Name']=='FEDERAL'
            look=slot['Name'].startswith('LOOK ')
            primary=FEDERAL[k] if federal else LAYOUTS[k]
            if not federal and k==0 and len(slot['Name'])>2:
                primary=((77,14,171,27),*primary[1:])
            layouts=[PAIRED[k],primary] if look and k in PAIRED else [primary]
            # Felicidade imprime a data à parte. Priorizar a tabela inteira.
            areas=crops[::-1] if k==2 and not federal else crops
            if k==2 and not federal:
                layouts.insert(0,FELICIDADE_QUADRO_LARGO)
            if bom_compact and not federal:
                # Usar uma única geometria evita ler a linha seguinte
                # como se fosse a posição atual no recorte antigo.
                layouts=[BOM_COMPACT_LOOK] if look else [BOM_COMPACT_RIO]
                areas=[None]
            if jb:
                # Nesse formato o cabeçalho contém data e hora nas duas colunas.
                # O recorte antigo perde o início da sigla e a base da data.
                layouts=[JB_LOOK] if look else [JB_RIO]
                areas=[None]
            options=dict(require_date=require_date or jb,live=live)
            def attempts():
                passes=[]
                for layout in layouts:
                    extra=()
                    if k==0 and not federal:
                        if layout is BOM_COMPACT_LOOK:
                            extra=(BOM_COMPACT_SHORT_LOOK,BOM_COMPACT_SHORT_RIO)
                        elif layout is BOM_COMPACT_RIO:
                            extra=(BOM_COMPACT_SHORT_RIO,)
                        else:
                            extra=((335,13,377,27),(104,13,144,27)) if layout is PAIRED[0] else ((104,13,144,27),)
                    if k==2 and not federal:
                        extra=(FELICIDADE_DATA_LARGA if layout is FELICIDADE_QUADRO_LARGO else (291,41,339,51),)
                    for area in areas:
                        cells=scan(layout,area,extra)
                        paired=same_frame and (layout is PAIRED.get(k) or layout is BOM_COMPACT_LOOK)
                        passes.append((cells,paired))
                        yield self.decode(cells.raw,slot,k,announced,same_frame=paired,**options)
                if hasattr(frame, 'shape'):
                    for cells,paired in passes:
                        yield self.reread(cells,range(len(cells.raw)),cells.raw,slot,k,announced,
                                          same_frame=paired,**options)
            return combine_rows(slot,attempts(),confirm_confidence=True)

        anchor=next((s for s in slots if live and k in PAIRED and announced
                     and s['Name']==announced['Name'] and not s['Name'].startswith('LOOK ')),None)
        anchor_reading=read_slot(anchor) if anchor else None
        readings=[]
        matched=set()
        for slot in slots:
            family=slot['Name'].startswith('LOOK ')
            if live and family in matched:
                reading=({},'Aguardando cabeçalho de '+slot['Name'])
            else:
                reading=anchor_reading if slot is anchor else read_slot(
                    slot,same_frame=bool(anchor_reading and anchor_reading[0]))
            if reading[0]:matched.add(family)
            readings.append(reading)
            if on_read is not None:on_read(slot,reading)
        return readings

    @staticmethod
    def header_error(values,slot,k,announced=None,*,require_date=False,live=False,same_frame=False):
        from channel import parse,DATE,TIME
        from datetime import date
        heading,score=values[0]
        federal=slot['Name']=='FEDERAL'
        context=(announced and announced['Day']==slot['Day'] and
                 (announced['Name']==slot['Name'] if live else announced['Time']==slot['Time']))
        known_day=not require_date and (context or same_frame)
        if federal and k in (0,2) and not DATE.search(heading):
            if (not context or not known_day or announced['Name']!='FEDERAL' or '/' in heading
                or not live and not TIME.search(heading)):
                return 'Aguardando cabeçalho da Federal'
            heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        if k==2 and not federal:
            stamp,conf=values[15]
            dated=DATE.search(heading)
            printed=DATE.fullmatch(stamp)
            stamped=printed if conf>=.80 else None
            if dated and stamped and parse('PT 12:00 '+dated[0])!=parse('PT 12:00 '+stamped[0]):
                return 'Datas divergentes'
            if not dated and printed:
                printed_slot=parse('PT 12:00 '+printed[0])
                if not printed_slot or printed_slot['Day']!=slot['Day']:
                    return 'Datas divergentes'
            if not dated and not stamped and not (live and known_day and '/' not in heading):
                return 'Aguardando data de '+slot['Name']
            if not dated and stamped:heading+=' '+stamp
        if k==0 and not federal:
            # No quadro sem relógio, só aceitar a sigla se o título datado
            # identificar a rodada e a coluna da esquerda também corresponder.
            if not TIME.search(heading) and not DATE.search(heading):
                short,conf=values[15]
                primary,primary_conf=values[-1]
                label='LOOK' if slot['Name'].startswith('LOOK ') else slot['Name']
                if (require_date or not context or min(conf,primary_conf)<.90 or
                    primary.upper()!=announced['Name'] or short.upper()!=label or
                    re.search(r'[0-9:/]',heading) or
                    (heading.strip(' -').upper() not in ('',label))):
                    return 'Aguardando cabeçalho de '+slot['Name']
                heading=short+' '+announced['Time']
                score=conf
            if not DATE.search(heading):
                if not known_day or '/' in heading:return 'Aguardando data de '+slot['Name']
                heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        if k==3 and not require_date and context and re.search(r'\d\d/\d\d$',heading):
            heading+='/'+slot['Day'][:4]
        if live and not DATE.search(heading) and known_day and '/' not in heading:
            heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        waiting='Aguardando cabeçalho de '+slot['Name']
        if live:
            identity=live_identity(heading,slot['Name'] if context else '')
            if score<.80 or identity!=(slot['Name'],slot['Day']):return waiting
        else:
            heading=with_federal_time(heading,slot)
            if federal and (len(DATE.findall(heading))!=1 or len(TIME.findall(heading))!=1):
                return 'Aguardando cabeçalho da Federal'
            header=parse(heading)
            if not header or score<.80 or any(header[v]!=slot[v] for v in ('Name','Day')):return waiting
            if header['Time']!=slot['Time']:
                return f"{slot['Name']} · quadro {header['Time']} · agenda {slot['Time']}"
        return None

    @staticmethod
    def decode(values,slot,k,announced=None,**options):
        issue=Board.header_error(values,slot,k,announced,**options)
        if issue:return {},issue
        federal=slot['Name']=='FEDERAL'
        found={i:row for i in range(1,8) if (row:=read_row(*values[2*i-1:2*i+1],i,federal))}
        return found,f"{slot['Name']} · {len(found)}/7"

    @staticmethod
    def can_retry_header(headings,slot,*,live):
        from channel import DATE,parse
        from datetime import date
        for heading in headings:
            for stamp in DATE.finditer(heading):
                printed=parse('PT 12:00 '+stamp[0])
                if not printed or printed['Day']!=slot['Day']:return False
        title=headings[0]
        if not DATE.search(title):
            title+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        if live:
            seen=live_identity(title,slot['Name'])
            return not seen or seen==(slot['Name'],slot['Day'])
        seen=parse(with_federal_time(title,slot))
        return not seen or all(seen[key]==slot[key] for key in ('Name','Day','Time'))

    def reread(self,cells,indices,values,slot,k,announced=None,*,header_recovered=False,excluded=(),live=False,**options):
        federal=slot['Name']=='FEDERAL'
        issue=self.header_error(values,slot,k,announced,live=live,**options)
        if issue:
            headings=(0,15) if k==2 and not federal else (0,)
            if not self.can_retry_header([values[i][0] for i in headings],slot,live=live):
                return {},issue
            if not any(number_text(values[2*i-1][0],i,federal) for i in range(1,8)):
                return {},issue
            changed=cells.retry([indices[i] for i in headings])
            replacements=[{i:changed[indices[i]]} for i in headings if indices[i] in changed]
            if len(replacements)>1:replacements.append({i:changed[indices[i]] for i in headings})
            for replacement in replacements:
                alternative=[replacement.get(i,cell) for i,cell in enumerate(values)]
                if not self.header_error(alternative,slot,k,announced,live=live,**options):
                    values=alternative
                    header_recovered=True
                    break
            else:
                return {},issue

        found={}
        needed={}
        for prize in range(1,8):
            if prize in excluded:continue
            index=2*prize-1
            number,group=values[index:index+2]
            row=read_row(number,group,prize,federal)
            if row:
                found[prize]=row
                if row[1]>=.90:continue
            parsed=number_text(number[0],prize,federal)
            group_id=read_group(group)
            inconsistent=bool(parsed and group_id is not None and group_id!=animal(parsed))
            fields=[]
            if not parsed or number[1]<.90 or inconsistent:fields.append(index)
            if group_id is None or inconsistent:fields.append(index+1)
            needed[prize]=fields
        improved=header_recovered
        focused=cells.retry([indices[i] for needed_cells in needed.values() for i in needed_cells])
        reserve={}
        for prize in needed:
            index=2*prize-1
            number,group=values[index:index+2]
            numbers=(number,focused.get(indices[index],number))
            groups=(group,focused.get(indices[index+1],group))
            candidates={}
            for n in numbers:
                for g in groups:
                    row=read_row(n,g,prize,federal)
                    if row:candidates[row[0]]=max(row[1],candidates.get(row[0],0))
            if len(candidates)==1:
                n,score=next(iter(candidates.items()))
                if prize not in found or score>found[prize][1]:
                    found[prize]=(n,min(score,.94))
                    improved=True
            elif not candidates and prize not in found:
                good_numbers={n for n in numbers if n[1]>=config.CONFIANCA_OCR_MINIMA and number_text(n[0],prize,federal)}
                good_groups={read_group(g) for g in groups if read_group(g) is not None}
                digits={number_text(n[0],prize,federal) for n in good_numbers}
                if len(digits)==1 and not good_groups:
                    reserve[indices[index+1]]=(prize,max(good_numbers,key=lambda n:n[1]),False)
                elif len(good_groups)==1 and not digits:
                    reserve[indices[index]]=(prize,(str(next(iter(good_groups))),.90),True)
        for index,recognized in cells.fallback(list(reserve)).items():
            prize,other,is_number=reserve[index]
            number,group=(recognized,other) if is_number else (other,recognized)
            row=read_row(number,group,prize,federal)
            if row:
                found[prize]=(row[0],min(row[1],.90))
                improved=True
        if header_recovered:
            found={prize:(number,min(score,.94)) for prize,(number,score) in found.items()}
        detail=f"{slot['Name']} · {len(found)}/7"
        return found,detail+(' · releitura' if improved and found else '')


def number_text(text,position,federal):
    if position==6 and re.fullmatch(r'\d{1,2}\.?\d{3}',text):text=text.replace('.','')[-4:]
    if position<=5 and re.fullmatch(r'\d{1,2}\.\d{3}',text):text=text.replace('.','')
    length=3 if position==7 else 5 if federal and position<=5 and len(text)==5 else 4
    return text if re.fullmatch('[0-9]{'+str(length)+'}',text) else None


def read_group(group):
    text,score=group
    if score>=.80 and re.fullmatch('[0-9]{1,2}',text) and 1<=int(text)<=25:return int(text)
    return None


def read_row(number,group,position,federal):
    text,score=number
    digits=number_text(text,position,federal)
    if digits and score>=config.CONFIANCA_OCR_MINIMA and read_group(group)==animal(digits):return digits,score
    return None


def seventh_matches(rows):
    # A tabela pode calcular a centena enquanto o 2º prêmio ainda está sendo digitado.
    # O produto só valida o que foi lido nas três células deste mesmo quadro.
    if 7 not in rows or not all(i in rows and re.fullmatch('[0-9]{4}',rows[i][0]) for i in (1,2)):
        return False
    product=int(rows[1][0])*int(rows[2][0])
    return rows[7][0]==f'{product//1000%1000:03d}'


class Verify:
    def __init__(self,round_name):
        self.check_seventh=round_name in ('PPT','PTM','PT','PTV','PTN','COR') or round_name.startswith('LOOK ')
        self.audio=deque(maxlen=5)
        self.waiting=deque(maxlen=10)
        self.sent=set()
        self.visual={}

    def admit(self,i,n,origin):
        if (i,n) not in self.sent:
            self.sent.add((i,n))
            yield i,n,origin

    def video(self,rows,pts):
        # A sexta posição é a soma final dos cinco primeiros prêmios. Durante
        # a apuração alguns canais exibem uma soma parcial com alta confiança.
        # Publicar somente o número lido quando ele confere com o quadro completo.
        if 6 in rows and (not all(i in rows for i in range(1,6)) or
                          rows[6][0]!=f'{sum(int(rows[i][0]) for i in range(1,6))%10000:04d}'):
            rows={i:row for i,row in rows.items() if i!=6}
        if self.check_seventh and 7 in rows and not seventh_matches(rows):
            rows={i:row for i,row in rows.items() if i!=7}
        if self.waiting:
            # Uma fala atrasada só confirma o número ainda visível na mesma posição.
            self.waiting=deque(((t,i,n) for t,i,n in self.waiting
                                if i in rows and n==rows[i][0]),
                               maxlen=self.waiting.maxlen)
        for prize in self.visual.keys()-rows.keys():
            del self.visual[prize]
        for i,(n,c) in sorted(rows.items()):
            if c>=config.CONFIANCA_OCR_ALTA:
                self.visual.pop(i,None)
                yield from self.admit(i,n,'OCR')
            elif any(n in values and start-1.5<=pts<=start+4.5 for start,values in self.audio):
                yield from self.admit(i,n,'OCR + voz')
            else:
                self.waiting.append((pts,i,n))
                if c<.90:
                    self.visual.pop(i,None)
                    continue
                previous,count,last=self.visual.get(i,('',0,pts))
                if n!=previous or pts<last or pts-last>8:
                    self.visual[i]=(n,1,pts)
                elif pts-last>=.45:
                    self.visual[i]=(n,count+1,pts)
                    if count>=2:
                        yield from self.admit(i,n,'OCR em 3 quadros')

    def speech(self,values,pts):
        self.audio.append((pts,values))
        for t,i,n in self.waiting:
            if n in values and pts-1.5<=t<=pts+4.5:
                yield from self.admit(i,n,'OCR + voz')


class OcrAudit:
    """Compara posições distintas com os portais, sem autorizar publicações."""
    def __init__(self):
        self.readings={}

    def add(self,slot,hits):
        for prize,number,_ in hits:
            self.readings.setdefault((slot['Day'],slot['Name'],slot['Time'],prize),set()).add(number)

    def summary(self,results):
        saved={(r['Day'],r['Name'],r['Prize']):r for r in results}
        stats={}
        for (day,name,hour,prize),numbers in self.readings.items():
            counts=stats.setdefault((day,name,hour),[0,0,0])
            counts[0]+=1
            row=saved.get((day,name,prize))
            # Uma publicação do próprio leitor não serve como confirmação independente.
            if row and row['Origin'].startswith(('Rio · ','LOOK · ')):
                counts[1 if numbers=={row['Number']} else 2]+=1
        parts=[]
        for (day,name,hour),(read,equal,diff) in sorted(stats.items()):
            text=f"{day[8:]}/{day[5:7]} {name} {hour} · {read}/7 lidos"
            if equal or diff:text+=f" · {equal} "+("igual" if equal==1 else "iguais")+" ao portal"
            if diff:text+=f" · {diff} "+("divergente" if diff==1 else "divergentes")
            parts.append(text)
        return ' • '.join(parts)
