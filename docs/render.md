# Coleta diária de Rio e LOOK no Render

`motor/render_daily.py` coleta os portais públicos no servidor. A rotina usa a data de Brasília e inclui cada posição assim que dois portais concordam. As retiradas e as posições já publicadas têm prioridade.

No serviço que atende `https://kiara-android-online.onrender.com/v1/state`, inclua `motor` no `PYTHONPATH` e instale `lxml` junto das dependências existentes. Inicie uma instância por processo e aplique a atualização quando a rota montar a resposta atual.

```python
from render_daily import DailyResults

daily = DailyResults()
daily.start()

# Na rota /v1/state, depois da consulta ao histórico e à agenda existentes.
response = daily.enrich(response)
```

A rotina consulta imediatamente ao iniciar e a cada minuto enquanto o serviço estiver disponível. O coletor mantém os dados confirmados do dia e do anterior em memória durante falhas de consulta. A gravação do histórico continua a cargo do armazenamento do serviço. Use `daily.stop()` no encerramento do processo.

O APK 3.0.3 continua usando o mesmo endereço e o mesmo formato de resposta. A homologação em `checks/render_daily_test.py` verifica posições parciais, datas, retiradas e a virada do dia.
