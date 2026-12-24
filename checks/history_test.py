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
