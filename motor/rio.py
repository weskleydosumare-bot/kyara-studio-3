"""Confirma resultados do Rio em páginas públicas quando a live não está disponível."""
from datetime import datetime
from lxml import html
import re
from look import text,same_day,read_seven,obtain,first_valid

SOURCES={
    "Certo":"https://bichocerto.com/resultados/rj/para-todos/",
    "Loterias":"https://bicholoterias.com.br/resultado-deu-no-poste/",
    "Fácil":"https://www.resultadofacil.com.br/resultados-pt-rio-de-hoje",
}
HOURS={9:"PPT",11:"PTM",14:"PT",16:"PTV",18:"PTN",19:"PTN",21:"COR"}

def parse_page(source,body,day):
    root=html.fromstring(body.decode("utf-8","replace"))
    target=datetime.fromisoformat(day).date()
    if source=="Certo":
        cards=root.xpath('//div[starts-with(@id,"div_display_")]')
    elif source=="Loterias":
        cards=root.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," caixa-tabela ")]')
    else:
        cards=root.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," rf-primeiro-card ")]')
    found={}
    for card in cards:
        label=text(card)
        if not same_day(label,target):continue
        if source=="Certo":
            m=re.search(r'Resultado\s+(PPT|PTM|PTV|PTN|PT|COR|CORUJA)-RJ\s+(\d{1,2}):\d\d',label[:300],re.I)
            name=m.group(1).upper().replace("CORUJA","COR") if m else None
            if m and HOURS.get(int(m[2]))!=name:continue
        elif source=="Loterias":
            m=re.search(r'Deu no Poste RJ\s+(\d{1,2})\s+Horas',label[:300],re.I)
            name=HOURS.get(int(m.group(1))) if m else None
        else:
            m=re.search(r'PT-RIO,\s*RJ,\s*(\d{1,2}):\d\d',label[:300],re.I)
            name=HOURS.get(int(m.group(1))) if m else None
        if not name:continue
        table=card.xpath('.//table')
        if not table:continue
        rows=read_seven(card,table[0],source)
        if rows:
            dest=found.setdefault(name,{})
            for i,n in rows.items():dest.setdefault(i,n)
    return found

def fetch():
    return obtain(SOURCES)

def agree(pages,day):
    return first_valid(pages,day,parse_page)
