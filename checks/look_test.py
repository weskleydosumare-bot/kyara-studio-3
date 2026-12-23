"""Confere os rótulos, a data, zeros à esquerda e a ordem da LOOK."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'motor'))
from look import parse_page,agree

def table(mismatch=False):
    numbers=['7953','0289','5379','9290','2867','5778','298']
    if mismatch:numbers[1]='0288'
    rows=''.join('<tr><td>%dº</td><td>%s</td><td>%s</td></tr>'%(i+1,n,'14' if i==0 else '23' if i==1 and not mismatch else '22' if i==1 else ['','',20,23,17,20,25][i]) for i,n in enumerate(numbers))
    return '<table>'+rows+'</table>'

def run():
    date='08/12/2026'
    a=f'<div id="div_display_11"><h5>Resultado LOOK-GO 11:20</h5><p>{date}</p>{table()}</div>'.encode()
    b=f'<div class="caixa-tabela"><h4>Jogo do Bicho Look 11 Horas (11h20min)</h4><p>{date}</p>{table(True)}</div>'.encode()
    c=f'<div class="rf-primeiro-card">LOOK - GOIÁS, 11h - Resultado do dia {date}{table()}</div>'.encode()
    pages={'Certo':a,'Loterias':b,'Fácil':c}
    single=agree({'Certo':a},'2026-12-08')
    assert len(single['LOOK 11'])==7 and single['LOOK 11'][7][0]=='298'
    ten=b.replace(b' (11h20min)',b' (11h20min) 1 ao 10')
    assert parse_page('Loterias',ten,'2026-12-08')=={}
    found=agree(pages,'2026-12-08')
    assert found['LOOK 11'][1][0]=='7953'
    assert found['LOOK 11'][2][0]=='0289'
    assert len(found['LOOK 11'])==7
    assert parse_page('Certo',a,'2026-12-09')=={}
    assert parse_page('Certo',a.replace(b'11:20',b'12:20'),'2026-12-08').get('LOOK 11') is None
    print('LOOK · data, turno, fonte única, divergência e zeros OK')
if __name__=='__main__':run()
