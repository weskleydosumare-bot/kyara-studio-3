"""Valida histórico isolado, sem consultar os sites externos."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from look_test import table
import history

def run():
    day = '2026-12-22'
    def sample(title):
        return f'<div><h3>{title} - Resultado do dia 22/12/2026</h3>{table()}</div>'.encode()
    a = sample('LOOK - GOIÁS, 11h')
    b = sample('PT-RIO, RJ, 09:20')
    assert history.read_first(a+b,'LOOK',day)=={'LOOK 11':'7953'}
    assert history.read_first(a+b,'Rio',day)=={'PPT':'7953'}
    assert not history.read_first(a,'LOOK','2026-12-23')
    assert not history.read_first(sample('LOOK - GOIÁS, 11h 1º ao 10'),'LOOK',day)
    events = []
    def send(key,value,**data):
        assert key=='history' and set(data)=={'History'}
        events.append(data['History'])
    with tempfile.TemporaryDirectory() as d:
        file = Path(d)/'historico-primeiros.json'
        file.write_text('{')
        def state():return dict(day='2026-12-23',prefs={'Running':True})
        with patch.object(history,'fetch_day',side_effect=lambda k,d:{'PT' if k=='Rio' else 'LOOK 11':'0100'}) as get, patch.object(history.time,'sleep'):
            assert history.refresh(state,send,file)==60
            assert history.refresh(state,send,file)==60 and get.call_count==60
        assert len(events[-1])==60 and all(x['Day']<'2026-12-23' and x['Number']=='0100' for x in events[-1])
        assert len(json.loads(file.read_text()))==60
    print('Histórico por praça, 30 dias, cache e exclusão do dia atual OK')

if __name__=='__main__':
    run()

def ranking(region,groups,mode="1º Prêmio no Geral"):
    rows = ''.join(f'<tr><td>{i}º 🐘 {g:02d} - Grupo atrasado há {d} dias</td></tr>'
                   for i,(g,d) in enumerate(groups,1))
    return (f'<div id="div_display">OS GRUPOS MAIS ATRASADOS<div class="card-body"><div>{region}</div>'
            f'<div>{mode}</div><div><table>{rows}</table></div></div></div>').encode()

groups = [(12,8),(16,5),(22,5),(24,5),(17,4)]
region = "Look Goiás"
assert history.read_ranking(ranking(region,groups),"LOOK")==[dict(Group=g,Days=d) for g,d in groups]
for bad in [ranking("PT Rio de Janeiro",groups),ranking(region,groups,"1º ao 5º"),
            ranking(region,groups[:4]),ranking(region,groups[:4]+[(12,4)]),
            ranking(region,groups[:4]+[(17,6)])]:
    try:
        history.read_ranking(bad,"LOOK")
    except ValueError:
        continue
    raise AssertionError("ranking incorreto")
print("Bicho Certo, praça, modalidade, ordem, empate e amostra parcial OK")
