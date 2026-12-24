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

def animal(number): return ((int(number[-2:]) or 100)-1)//4+1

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

    def scan(self,frame,layout,crop=None,dy=0,extra=()):
        import cv2
        if crop and any(crop):
            x,y,w,h=crop
            H,W=frame.shape[:2]
            frame=frame[round(y*H):round((y+h)*H),round(x*W):round((x+w)*W)]
        im=cv2.resize(frame,(1440,810),interpolation=cv2.INTER_CUBIC)
        (a,b,c,d),n,g,centers,r=layout
        boxes=[im[b*3:d*3,a*3:c*3]]
        for y in centers:
            for l,u in (n,g):
                boxes.append(im[(y+dy-r)*3:(y+dy+r)*3,l*3:u*3])
        for x1,y1,x2,y2 in extra:
            boxes.append(im[y1*3:y2*3,x1*3:x2*3])
        with self.lock:
            try:out=list(self.reader.predict(boxes,batch_size=len(boxes)))
            except (RuntimeError,ValueError,NotImplementedError):
                if not self.fast:raise
                self.fast=False
                self.reader=self.load(False)
                out=list(self.reader.predict(boxes,batch_size=len(boxes)))
        return [(x['rec_text'].strip(),round(float(x['rec_score']),4)) for x in out]

    def read(self,frame,slot,crop=None,channel=None,announced=None):
        return self.read_all(frame,[slot],crop,channel,announced)[0]

    def read_all(self,frame,slots,crop=None,channel=None,announced=None):
        """Uma leitura por tabela, mesmo quando o vídeo alterna duas rodadas."""
        from channel import CHANNELS
        k=CHANNELS.index(channel or CHANNELS[0])
        if not slots:return []
        crops=[crop,None] if crop and any(crop) else [None]
        if k==2:
            # Felicidade alterna Rio e LOOK na mesma área e imprime a data à parte.
            # A tabela completa tem preferência sobre um recorte antigo que a corta.
            for area in reversed(crops):
                values=self.scan(frame,LAYOUTS[k],area,0,((291,41,339,51),))
                readings=[self.decode(values,slot,k,announced) for slot in slots]
                if any(rows for rows,_ in readings):break
            return readings
        readings=[]
        for slot in slots:
            look=slot['Name'].startswith('LOOK ')
            layout=PAIRED[k] if look and k in PAIRED else LAYOUTS[k]
            extra=()
            if k==0:
                if not look and len(slot['Name'])>2:
                    layout=((77,14,171,27),*layout[1:])
                extra=((335,13,377,27),(104,13,144,27)) if look else ((104,13,144,27),)
            if k==4 and slot['Name']=='FEDERAL':
                layout=((32,37,212,54),*layout[1:])
            for area in crops:
                values=self.scan(frame,layout,area,0,extra)
                reading=self.decode(values,slot,k,announced)
                if reading[0]:break
            readings.append(reading)
        return readings

    @staticmethod
    def decode(values,slot,k,announced=None):
        from channel import parse,DATE,TIME
        from datetime import date
        heading,score=values[0]
        if k==2:
            stamp,conf=values[15]
            if not DATE.fullmatch(stamp) or conf<.80 or DATE.search(heading):
                return {},'Aguardando data de '+slot['Name']
            heading+=' '+stamp
        if k==0:
            # No quadro sem relógio, só aceitar a sigla se o título datado
            # identificar a rodada e a coluna da esquerda também corresponder.
            if not TIME.search(heading) and not DATE.search(heading):
                short,conf=values[15]
                primary,primary_conf=values[-1]
                label='LOOK' if slot['Name'].startswith('LOOK ') else slot['Name']
                if (not announced or min(conf,primary_conf)<.90 or
                    announced['Day']!=slot['Day'] or announced['Time']!=slot['Time'] or
                    primary.upper()!=announced['Name'] or short.upper()!=label or
                    re.search(r'[0-9:/]',heading) or
                    (heading.strip(' -').upper() not in ('',label))):
                    return {},'Aguardando cabeçalho de '+slot['Name']
                heading=short+' '+announced['Time']
                score=conf
            if not DATE.search(heading):
                heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
        if k==3 and re.search(r'\d\d/\d\d$',heading):heading+='/'+slot['Day'][:4]
        if slot['Name']=='FEDERAL' and re.fullmatch(
            r'\s*(?:LOTERIA\s+)?FEDERAL\s+\d{1,2}/\d{1,2}/(?:20)?\d\d\s*',heading,re.I):
            # O dia impresso precisa coincidir. O horário vem do anúncio datado.
            heading+=' '+slot['Time']
        header=parse(heading)
        if not header or score<.80 or any(header[v]!=slot[v] for v in ('Name','Day','Time')):
            return {},'Aguardando cabeçalho de '+slot['Name']
        found={}
        for i in range(1,8):
            (n,c),(g,conf)=values[2*i-1:2*i+1]
            if i==6 and re.fullmatch(r'\d{1,2}\.?\d{3}',n):n=n.replace('.','')[-4:]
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

    def admit(self,i,n,origin):
        if (i,n) not in self.sent:
            self.sent.add((i,n))
            yield i,n,origin

    def video(self,rows,pts):
        for i,(n,c) in sorted(rows.items()):
            if c>=config.CONFIANCA_OCR_ALTA:
                yield from self.admit(i,n,'OCR')
            elif any(n in values and start-1.5<=pts<=start+4.5 for start,values in self.audio):
                yield from self.admit(i,n,'OCR + voz')
            else:self.waiting.append((pts,i,n))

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
