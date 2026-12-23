"""Coleta LOOK Goiás. Usa o quadro da rodada com classificação de sete posições."""
from datetime import datetime
from lxml import html
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor,as_completed
import re

SOURCES={
    "Certo":"https://bichocerto.com/resultados/lk/look/",
    "Loterias":"https://bicholoterias.com.br/resultado-look-loterias-goias/",
    "Fácil":"https://www.resultadofacil.com.br/resultados-look-loterias-de-hoje",
}
NUMBER=re.compile(r"^[0-9]{3,4}$")
PRIZE=re.compile(r"^([1-7])º")
DATE=re.compile(r"\b([0-3]?\d/[01]?\d/20\d\d)\b")

def group(number):
    return ((int(number[-2:]) or 100)-1)//4+1

def text(node):
    return ' '.join(' '.join(node.xpath('.//text()')).split())

def cells(row):
    return [text(cell) for cell in row.xpath('./td')]

def same_day(label,target):
    for stamp in DATE.findall(label[:1000]):
        try:
            if datetime.strptime(stamp,'%d/%m/%Y').date()==target:return True
        except ValueError:pass
    return False

def read_seven(card,table,source):
    # Algumas páginas repetem a rodada numa segunda tabela de dez milhares,
    # ordenada pelo número. Ela não contém a classificação dos sete prêmios.
    if re.search(r'1[º°o]?\s*(?:ao|a|-)\s*10',text(card)[:200],re.I):return {}
    rows={}
    for row in table.xpath('.//tr'):
        cols=cells(row)
        if len(cols)<2:continue
        match=PRIZE.match(cols[0])
        if not match:continue
        i=int(match[1])
        if i in rows:continue
        if i==6 and 7 in rows:break
        number_cell=2 if source=="Certo" and len(cols)>=5 else 1
        raw=cols[number_cell].strip()
        if not re.fullmatch(r'[0-9]{3,5}',raw):continue
        extra=' '.join(cols[number_cell+1:])
        if source=='Loterias' and i==6:
            if 'soma' not in extra.lower():continue
            raw=raw[-4:]
        if len(raw)!=(3 if i==7 else 4):continue
        if i<=5 or (source=='Certo' and len(cols)>=5):
            if not re.search(r'(?<!\d)0?'+str(group(raw))+r'(?!\d)',extra):continue
        rows[i]=raw
    return rows

def get_one(source,url):
    req=Request(url,headers={'User-Agent':'Mozilla/5.0 (Kyara Studio 3; results)','Cache-Control':'no-cache'})
    with urlopen(req,timeout=8) as response:
        if 'text/html' not in response.headers.get('Content-Type',''):return None
        body=response.read(2_000_001)
        return body if len(body)<=2_000_000 else None

def obtain(sources):
    pages={}
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={pool.submit(get_one,k,u):k for k,u in sources.items()}
        for task in as_completed(jobs):
            try:body=task.result()
            except Exception:continue
            if body:pages[jobs[task]]=body
    return pages

def first_valid(pages,day,parser):
    chosen={}
    for source in ('Certo','Fácil','Loterias'):
        if not pages.get(source):continue
        try:rounds=parser(source,pages[source],day)
        except (ValueError,TypeError,html.etree.ParserError):continue
        for slot,rows in rounds.items():
            dest=chosen.setdefault(slot,{})
            for i,n in rows.items():dest.setdefault(i,(n,[source]))
    return chosen

def parse_page(source,body,day):
    root=html.fromstring(body.decode('utf-8','replace'))
    target=datetime.fromisoformat(day).date()
    found={}
    if source=="Certo":
        cards=root.xpath('//div[starts-with(@id,"div_display_")]')
        title=re.compile(r'Resultado\s+LOOK-GO\s+(\d{1,2}):20',re.I)
    elif source=="Loterias":
        cards=root.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," caixa-tabela ")]')
        title=re.compile(r'Jogo do Bicho Look\s+(\d{1,2})\s+Horas',re.I)
    else:
        cards=root.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," rf-primeiro-card ")]')
        title=re.compile(r'LOOK\s*-\s*GOIÁS,\s*(\d{1,2})h',re.I)
    for card in cards:
        label=text(card)
        match=title.search(label[:800])
        if not match or not same_day(label,target):continue
        hour=int(match.group(1))
        if hour>23:continue
        table=card.xpath('.//table')
        if not table:continue
        rows=read_seven(card,table[0],source)
        if rows:
            dest=found.setdefault(f'LOOK {hour:02d}',{})
            for i,n in rows.items():dest.setdefault(i,n)
    return found

def fetch():
    return obtain(SOURCES)

def agree(pages,day):
    return first_valid(pages,day,parse_page)
