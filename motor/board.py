"""Leitura por quadro e posição. Coordenadas relativas a 480 × 270."""
import config,re,threading
from collections import deque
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

# O quadro largo do CanalFelicidadeJB usa um cabeçalho e linhas mais baixos.
FELICIDADE_QUADRO_LARGO=((173,18,347,38),(161,217),(221,249),
                       [84,106,128,150,172,191,209],9)
FELICIDADE_DATA_LARGA=(294,43,347,58)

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
    message = 'Aguardando cabeçalho de '+slot['Name']
    for rows, detail in readings:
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

    @staticmethod
    def cropped(frame,crop):
        if crop and any(crop):
            x,y,w,h=crop
            H,W=frame.shape[:2]
            frame=frame[round(y*H):round((y+h)*H),round(x*W):round((x+w)*W)]
        return frame

    def scan(self,frame,layout,crop=None,dy=0,extra=()):
        import cv2
        im=cv2.resize(self.cropped(frame,crop),(1440,810),interpolation=cv2.INTER_CUBIC)
        (a,b,c,d),n,g,centers,r=layout
        boxes=[trim_header(im[b*3:d*3,a*3:c*3])]
        for y in centers:
            for l,u in (n,g):
                boxes.append(im[(y+dy-r)*3:(y+dy+r)*3,l*3:u*3])
        for x1,y1,x2,y2 in extra:
            boxes.append(im[y1*3:y2*3,x1*3:x2*3])
        return self.predict(boxes,len(boxes))

    def predict(self,boxes,batch_size):
        with self.lock:
            try:out=list(self.reader.predict(boxes,batch_size=batch_size))
            except (RuntimeError,ValueError,NotImplementedError):
                if not self.fast:raise
                self.fast=False
                self.reader=self.load(False)
                out=list(self.reader.predict(boxes,batch_size=batch_size))
        return [(x['rec_text'].strip(),round(float(x['rec_score']),4)) for x in out]

    def scan_sixth(self,frame,crop):
        import cv2
        im=cv2.resize(self.cropped(frame,crop),(900,506),interpolation=cv2.INTER_CUBIC)
        # A faixa estreita cortava os dois últimos dígitos do ano da Federal.
        # Variar só a altura, mantendo a data inteira nos três recortes.
        boxes=[trim_header(im[top:top+32,55:415]) for top in (87,90,98)]
        for offset in (0,5,10):
            for row in range(7):
                mid=164+round(row*49.5)+offset
                boxes.extend([im[mid-20:mid+20,84:208],im[mid-20:mid+20,217:260]])
        return self.predict(boxes,15)

    @staticmethod
    def sixth(values,slot,*,live=False):
        from channel import parse
        heads=[]
        for title,score in values[:3]:
            if score<.86:continue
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
                return {},'Cabeçalhos divergentes'
            heads.append((title,score))
        if not heads:return {},'Aguardando cabeçalho de '+slot['Name']
        variants={}
        for start in (3,17,31):
            rows,_=Board.decode([heads[0]]+values[start:start+14],slot,5,live=live)
            for i,(n,conf) in rows.items():
                scores=variants.setdefault(i,{})
                scores[n]=max(conf,scores.get(n,0))
        rows={i:next(iter(scores.items())) for i,scores in variants.items() if len(scores)==1}
        return rows,f"{slot['Name']} · {len(rows)}/7"

    def read(self,frame,slot,crop=None,channel=None,announced=None):
        return self.read_all(frame,[slot],crop,channel,announced)[0]

    def read_all(self,frame,slots,crop=None,channel=None,announced=None,*,require_date=False,live=False):
        """Uma leitura por tabela, mesmo quando o vídeo alterna duas rodadas."""
        from channel import CHANNELS
        k=CHANNELS.index(channel or CHANNELS[0])
        if not slots:return []
        crops=[crop,None] if crop and any(crop) else [None]
        if k==5:
            samples = []
            for area in crops:
                values=self.scan_sixth(frame,area)
                samples.append([self.sixth(values,slot,live=live) for slot in slots])
                if any(len(rows)==7 for rows,_ in samples[-1]):break
            return [combine_rows(slot, (sample[i] for sample in samples))
                    for i,slot in enumerate(slots)]
        scanned={}
        def scan(layout,area,extra):
            head,n,g,centers,radius=layout
            key=(head,n,g,tuple(centers),radius,tuple(area) if area is not None else None,extra)
            if key not in scanned:
                scanned[key]=(self.scan(frame,layout,area,0,extra) if extra
                              else self.scan(frame,layout,area))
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
            def attempts():
                for layout in layouts:
                    extra=()
                    if k==0 and not federal:
                        extra=((335,13,377,27),(104,13,144,27)) if layout is PAIRED[0] else ((104,13,144,27),)
                    if k==2 and not federal:
                        extra=(FELICIDADE_DATA_LARGA if layout is FELICIDADE_QUADRO_LARGO else (291,41,339,51),)
                    for area in areas:
                        values=scan(layout,area,extra)
                        yield self.decode(values,slot,k,announced,require_date=require_date,
                                          live=live,same_frame=same_frame and layout is PAIRED.get(k))
            return combine_rows(slot,attempts(),confirm_confidence=k==2 and not federal)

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
        return readings

    @staticmethod
    def decode(values,slot,k,announced=None,*,require_date=False,live=False,same_frame=False):
        from channel import parse,DATE,TIME
        from datetime import date
        heading,score=values[0]
        federal=slot['Name']=='FEDERAL'
        context=(announced and announced['Day']==slot['Day'] and
                 (announced['Name']==slot['Name'] if live else announced['Time']==slot['Time']))
        known_day=not require_date and (context or same_frame)
        if federal and k in (0,2) and not DATE.search(heading):
            if (not known_day or announced['Name']!='FEDERAL' or '/' in heading
                or not live and not TIME.search(heading)):
                return {},'Aguardando cabeçalho da Federal'
            heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        if k==2 and not federal:
            stamp,conf=values[15]
            dated=DATE.search(heading)
            printed=DATE.fullmatch(stamp)
            stamped=printed if conf>=.80 else None
            if dated and stamped and parse('PT 12:00 '+dated[0])!=parse('PT 12:00 '+stamped[0]):
                return {},'Datas divergentes'
            if not dated and printed:
                printed_slot=parse('PT 12:00 '+printed[0])
                if not printed_slot or printed_slot['Day']!=slot['Day']:
                    return {},'Datas divergentes'
            if not dated and not stamped and not (live and known_day and '/' not in heading):
                return {},'Aguardando data de '+slot['Name']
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
                    return {},'Aguardando cabeçalho de '+slot['Name']
                heading=short+' '+announced['Time']
                score=conf
            if not DATE.search(heading):
                if not known_day or '/' in heading:return {},'Aguardando data de '+slot['Name']
                heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        if k==3 and not require_date and context and re.search(r'\d\d/\d\d$',heading):
            heading+='/'+slot['Day'][:4]
        if live and not DATE.search(heading) and known_day and '/' not in heading:
            heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        waiting='Aguardando cabeçalho de '+slot['Name']
        if live:
            identity=live_identity(heading,slot['Name'] if context else '')
            if score<.80 or identity!=(slot['Name'],slot['Day']):return {},waiting
        else:
            heading=with_federal_time(heading,slot)
            if federal and (len(DATE.findall(heading))!=1 or len(TIME.findall(heading))!=1):
                return {},'Aguardando cabeçalho da Federal'
            header=parse(heading)
            if not header or score<.80 or any(header[v]!=slot[v] for v in ('Name','Day')):return {},waiting
            if header['Time']!=slot['Time']:
                return {},f"{slot['Name']} · quadro {header['Time']} · agenda {slot['Time']}"
        found={}
        for i in range(1,8):
            (n,c),(g,conf)=values[2*i-1:2*i+1]
            if i==6 and re.fullmatch(r'\d{1,2}\.?\d{3}',n):n=n.replace('.','')[-4:]
            if i<=5 and re.fullmatch(r'\d{1,2}\.\d{3}',n):n=n.replace('.','')
            length=3 if i==7 else 4
            if slot['Name']=='FEDERAL' and i<=5 and len(n)==5:length=5
            if not re.fullmatch('[0-9]{'+str(length)+'}',n):continue
            if not re.fullmatch('[0-9]{1,2}',g) or int(g)!=animal(n) or conf<.80:continue
            if c>=config.CONFIANCA_OCR_MINIMA:found[i]=(n,c)
        return found,f"{slot['Name']} · {len(found)}/7"

class Verify:
    def __init__(self):
        self.audio=deque(maxlen=5)
        self.waiting=deque(maxlen=10)
        self.sent=set()
        self.visual={}

    def admit(self,i,n,origin):
        if (i,n) not in self.sent:
            self.sent.add((i,n))
            yield i,n,origin

    def video(self,rows,pts):
        if not rows:
            self.waiting.clear()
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
