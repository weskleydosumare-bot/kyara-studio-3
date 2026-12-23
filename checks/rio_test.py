"""Confirma o Rio com data, horário, grupo e prioridade."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'motor'))
from rio import parse_page,agree

def table():
    return '<table><tbody><tr><td>1º</td><td>0119</td><td>05 Cachorro</td></tr><tr><td>2º</td><td>6307</td><td>02 Águia</td></tr><tr><td>6º</td><td>30166</td><td>Soma</td></tr></tbody></table>'

def run():
    a=f'<div id="div_display_11">Resultado PTM-RJ 11:30 08/12/2026 {table()}</div>'.encode()
    b=f'<div class="caixa-tabela bixo">Deu no Poste RJ 11 Horas PTM (11h20min) 08/12/2026 {table()}</div>'.encode()
    pages={'Certo':a,'Loterias':b}
    result=agree(pages,'2026-12-08')
    assert result['PTM'][1][0]=='0119'
    assert result['PTM'][2][0]=='6307'
    assert result['PTM'][6][0]=='0166'
    assert parse_page('Certo',a,'2026-12-09')=={}
    assert parse_page('Certo',a.replace(b'PTM-RJ',b'PTV-RJ'),'2026-12-08').get('PTM') is None
    altered=b.replace(b'0119',b'0118')
    assert agree({'Certo':a,'Loterias':altered},'2026-12-08')['PTM'][1][0]=='0119'
    assert agree({'Certo':a},'2026-12-08')['PTM'][2][0]=='6307'
    print('Rio · data, sigla, grupo, soma, zeros e fonte única OK')

if __name__=='__main__':run()
