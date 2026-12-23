"""Leitura por quadro e posição. Coordenadas relativas a 480 × 270."""
import config,re,threading
from collections import deque
# cabeçalho, coluna número, coluna grupo, centros das sete linhas, meia-altura
LAYOUTS={
  0: ((96,14,153,27),(44,87),(98,119),[76,99,122,145,167,190,213],9),
  1: ((99,10,370,36),(122,172),(178,216),[55,87,119,151,183,215,247],12),
  2: ((126,6,368,32),(151,209),(212,243),[76,100,123,146,169,190,207],9),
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

    def scan(self,frame,layout,crop=None,dy=0):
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
        with self.lock:
            try:out=list(self.reader.predict(boxes,batch_size=15))
            except (RuntimeError,ValueError,NotImplementedError):
                if not self.fast:raise
                self.fast=False
                self.reader=self.load(False)
                out=list(self.reader.predict(boxes,batch_size=15))
        return [(x['rec_text'].strip(),round(float(x['rec_score']),4)) for x in out]

    def read(self,frame,slot,crop=None,channel=None):
        from channel import CHANNELS,parse
        from datetime import date
        k=CHANNELS.index(channel or CHANNELS[0])
        look=slot['Name'].startswith('LOOK ')
        layout=PAIRED.get(k) if look and k in PAIRED else LAYOUTS[k]
        if k==0 and not look and len(slot['Name'])>2:
            layout=((77,14,171,27),*layout[1:])
        if k==4 and slot['Name']=='FEDERAL':
            layout=((32,37,212,54),*layout[1:])
        values=self.scan(frame,layout,crop)
        heading,score=values[0]
        if k in (0,2):heading+=' '+date.fromisoformat(slot['Day']).strftime('%d/%m/%Y')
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
