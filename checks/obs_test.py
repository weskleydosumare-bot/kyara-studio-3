"""Exercita o cliente obsws-python em um servidor de ensaio local v5."""
import json
from threading import Thread
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'motor'))
from obs_updater import StudioOBS, SCENES
from websockets.sync.server import serve

scenes=['Programa']
inputs={}
writes=[]
program='Programa'
slow_text_read=False
scenes_during_readback=[]
def on_socket(ws):
    global program
    ws.send(json.dumps({'op':0,'d':{'rpcVersion':1,'obsWebSocketVersion':'5.7.6'}}))
    assert json.loads(ws.recv())['op']==1
    ws.send(json.dumps({'op':2,'d':{'negotiatedRpcVersion':1}}))
    for msg in ws:
        req=json.loads(msg)['d']
        t=req['requestType']
        args=req.get('requestData') or {}
        res={}
        if t=='GetSceneList':res={'scenes':[{'sceneName':s} for s in scenes]}
        elif t=='GetInputList':res={'inputs':[{'inputName':n,'inputKind':d['inputKind']} for n,d in inputs.items()]}
        elif t=='GetVideoSettings':res={'baseWidth':1920,'baseHeight':1080}
        elif t=='CreateScene':scenes.append(args['sceneName'])
        elif t=='GetInputKindList':res={'inputKinds':['text_gdiplus_v3','browser_source']}
        elif t=='CreateInput':
            assert args['sceneName'] in scenes
            inputs[args['inputName']]=args
        elif t=='GetInputSettings':
            if slow_text_read and args['inputName']=='Texto_Resultado':
                scenes_during_readback.append(program)
                time.sleep(3.2)
            res={k:inputs[args['inputName']][k] for k in ('inputKind','inputSettings')}
        elif t=='GetSceneItemList':res={'sceneItems':[{'sourceName':n} for n,d in inputs.items() if d['sceneName']==args['sceneName']]}
        elif t in ('GetRecordStatus','GetStreamStatus'):res={'outputActive':False}
        elif t=='GetCurrentProgramScene':res={'currentProgramSceneName':program}
        elif t=='SetInputSettings':
            inputs[args['inputName']]['inputSettings'].update(args['inputSettings'])
            writes.append(args['inputSettings'])
        elif t=='SetCurrentProgramScene':program=args['sceneName']
        else:raise AssertionError(t)
        ws.send(json.dumps({'op':7,'d':{'requestType':t,'requestId':req['requestId'],'requestStatus':{'result':True,'code':100},'responseData':res}}))

with serve(on_socket,'127.0.0.1',0) as server:
    Thread(target=server.serve_forever,daemon=True).start()
    info={'prefs':{'Running':True,'Launch':False,'Port':server.socket.getsockname()[1],'Source':'Texto_Resultado','Switch':True},'password':'','scene':'espera','text':''}
    obs=StudioOBS('http://127.0.0.1:18863')
    assert obs.sync(info)=='Conectado'
    assert len(inputs)==3 and 'Programa' in scenes and program==SCENES['espera']
    info.update(scene='resultados',text='1º prêmio • 0194')
    slow_text_read=True
    try:
        assert obs.sync(info)=='Conectado'
    finally:
        slow_text_read=False
    assert program==SCENES['resultados']
    assert scenes_during_readback==[SCENES['resultados']]
    obs.close()
    assert obs.sync(info)=='Conectado' and len(writes)==1
    info.update(scene='espera',text='')
    assert obs.sync(info)=='Conectado'
    assert len(writes)==2 and writes[1]['text']=='' and program==SCENES['espera']
    obs.close()
    program='Programa'
    info['prefs']['Switch']=False
    assert obs.sync(info)=='Conectado' and program=='Programa'
    info['prefs']['Switch']=True
    assert obs.sync(info)=='Conectado' and program==SCENES['espera']
    obs.close()
    # As fontes já abertas no OBS precisam carregar o novo rodapé na primeira conexão.
    for path,name in SCENES.items():
        inputs['Tela '+name]['inputSettings']['url']=obs.url+'/'+path+'?placar=primeiros'
    count=len(writes)
    assert obs.sync(info)=='Conectado'
    assert sorted(s['url'] for s in writes[count:])==sorted(
        obs.url+'/'+path+'?placar=primeiros-do-dia' for path in SCENES)
    assert obs.sync(info)=='Conectado' and len(writes)==count+2
    obs.close()
    # O operador pode pausar com uma fonte preenchida por uma sessão anterior.
    inputs['Texto_Resultado']['inputSettings']['text']='Primeiro prêmio anterior'
    paused=StudioOBS('http://127.0.0.1:18863')
    assert paused.sync(dict(info,textSuppressed=True))=='Conectado'
    assert inputs['Texto_Resultado']['inputSettings']['text']==''
    paused.close()
    server.shutdown()
print('OBS v5 · criação, preservação de cena, troca, reconexão e deduplicação OK')


from unittest.mock import patch
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import obs_updater

def restart_when_obs_closes():
    adapter=StudioOBS('http://127.0.0.1:18863')
    info={'prefs':{'Running':True,'Launch':True,'Port':4455,'Source':'Texto_Resultado'},
          'password':'','scene':'espera','text':''}
    with patch('obsws_python.ReqClient',side_effect=ConnectionRefusedError), \
         patch('obs_updater.abrir_obs') as launch, patch('obs_updater.time.monotonic') as now:
        now.return_value=0
        assert adapter.sync(info)=='Aguardando OBS · abertura automática'
        now.return_value=5
        adapter.sync(info)
        assert launch.call_count==1
        now.return_value=16
        assert adapter.sync(info)=='Aguardando OBS · abertura automática'
        assert launch.call_count==2
        info['prefs']['Launch']=False
        now.return_value=60
        adapter.sync(info)
        assert launch.call_count==2

restart_when_obs_closes()
print('OBS v5 · abertura automática retomada após queda, com intervalo e respeito à configuração')


def retry_identification_with_updated_settings():
    attempts = 0
    accept = False
    elapsed = 0

    def identify(ws):
        nonlocal attempts
        attempts += 1
        if accept:
            return on_socket(ws)
        ws.send(json.dumps({'op': 0, 'd': {'rpcVersion': 1, 'authentication': {
            'challenge': 'ensaio-identificacao', 'salt': 'ensaio-local',
        }}}))
        assert json.loads(ws.recv())['op'] == 1
        ws.close(code=4009, reason='AuthenticationFailed')

    with serve(identify, '127.0.0.1', 0) as server, \
         patch.object(obs_updater, 'time', SimpleNamespace(monotonic=lambda: elapsed)):
        Thread(target=server.serve_forever, daemon=True).start()
        info = {'prefs': {'Running': True, 'Launch': False, 'Switch': True,
                          'Port': server.socket.getsockname()[1], 'Source': 'Texto_Resultado'},
                'password': 'senha-de-ensaio-antiga', 'scene': 'espera', 'text': ''}
        adapter = StudioOBS('http://127.0.0.1:18863')
        try:
            expected = 'Falha na identificação do OBS · confira a senha'
            assert adapter.sync(info) == expected
            elapsed = 3
            assert adapter.sync(info) == expected and attempts == 1
            elapsed = 16
            assert adapter.sync(info) == expected and attempts == 2
            elapsed = 17
            accept = True
            info['password'] = 'senha-de-ensaio-atualizada'
            assert adapter.sync(info) == 'Conectado' and attempts == 3
            assert adapter.sync(info) == 'Conectado' and attempts == 3
        finally:
            adapter.close()
            server.shutdown()


retry_identification_with_updated_settings()
print('OBS v5 · falha de identificação, intervalo e reconexão imediata ao corrigir ajustes OK')


def abrir_a_copia_portatil():
    with TemporaryDirectory() as base:
        perfil = Path(base)
        portatil = perfil / "OBS PORTATIL" / "bin" / "64bit" / "obs64.exe"
        portatil.parent.mkdir(parents=True)
        portatil.touch()
        outro_obs = perfil / "outro OBS" / "obs64.exe"
        with patch.object(obs_updater.config, "PASTA", perfil / "motor"), \
             patch.object(obs_updater.config, "OBS_EXECUTAVEL", ""), \
             patch.object(obs_updater, "os", SimpleNamespace(name="nt")), \
             patch.object(obs_updater.subprocess, "CREATE_NO_WINDOW", 0, create=True), \
             patch("obs_updater.subprocess.run") as processos, \
             patch("obs_updater.subprocess.Popen") as abrir:
            processos.return_value.stdout = str(outro_obs) + "\n"
            obs_updater.abrir_obs()
            abrir.assert_called_once_with([str(portatil.resolve()), "--portable", "--multi"], cwd=portatil.resolve().parent)
            abrir.reset_mock()
            processos.return_value.stdout += str(portatil.resolve()) + "\n"
            obs_updater.abrir_obs()
            abrir.assert_not_called()


abrir_a_copia_portatil()
print("OBS Portátil · abre com outro OBS em execução e preserva a instância portátil existente")


def verificar_captura():
    import base64, hashlib
    from io import BytesIO
    from PIL import Image, ImageDraw
    from programa import ProgramProof, capture_image, completed, trim, RESULTS

    class FakeOBS:
        def __init__(self):
            self.scene=RESULTS
            self.enabled=True
            self.blank=False
            self.switch=False
            self.count=0

        def get_current_program_scene(self):
            return SimpleNamespace(scene_name=self.scene)

        def get_scene_item_list(self,scene):
            assert scene==RESULTS
            return SimpleNamespace(scene_items=[dict(sourceName='Tela '+scene,sceneItemEnabled=self.enabled)])

        def get_stream_status(self):
            return SimpleNamespace(output_active=False)

        def get_record_status(self):
            return SimpleNamespace(output_active=True)

        def send(self,method,args):
            assert method=='GetSourceScreenshot' and args['sourceName']==RESULTS
            self.count+=1
            image=Image.new('RGB',(1600,900))
            if not self.blank:ImageDraw.Draw(image).rectangle((0,0,800,450),fill='white')
            with BytesIO() as data:
                image.save(data,format='PNG')
                if self.switch:self.scene='Outra'
                return SimpleNamespace(image_data='data:image/png;base64,'+base64.b64encode(data.getvalue()).decode())

        def disconnect(self):pass

    obs=FakeOBS()
    obs.scene='Outra'
    assert capture_image(obs) is None and obs.count==0
    obs.scene=RESULTS
    obs.enabled=False
    assert capture_image(obs) is None and obs.count==0
    obs.enabled=True
    obs.blank=True
    assert capture_image(obs) is None
    obs.blank=False
    obs.switch=True
    assert capture_image(obs) is None
    obs=FakeOBS()
    rio=dict(Day='2026-12-28',Time='16:20',Name='PTV')
    look=dict(rio,Name='LOOK 16')
    rows=[dict(slot,Prize=i,Origin='OCR + voz' if slot==rio else 'LOOK · Fácil',At=1000+i,Number='099' if i==7 else '0263')
          for slot in (rio,look) for i in range(1,8)]
    info=dict(day=rio['Day'],focus=look,pair=rio,results=rows,prefs=dict(Running=True,Port=4457,Switch=True),
              stage='Concluída',mode='auto',scene='resultados')
    assert not completed(dict(info,mode='resultados'))
    assert not completed(dict(info,results=rows[:-1]))
    assert not completed(dict(info,results=rows[:-1]+[rows[0]]))
    with TemporaryDirectory() as tmp, patch('obsws_python.ReqClient',return_value=obs):
        proof=ProgramProof(tmp)
        proof.read(look,[(7,'099','OCR')],'@exemplo')
        proof.read(look,[(6,'9999','OCR')],'@divergente')
        proof.observe(info,True,'privado')
        assert not proof.job
        proof.retry_at=0
        proof.observe(info,True,'privado')
        proof.job.join(timeout=5)
        assert not proof.job.is_alive() and proof.done
        proof.retry_at=0
        proof.observe(info,True,'privado')
        assert obs.count==1
        report,=Path(tmp).glob('*.json')
        meta=json.loads(report.read_text('utf8'))
        assert meta['SHA256']==hashlib.sha256(report.with_suffix('.png').read_bytes()).hexdigest()
        assert not meta['Streaming'] and meta['Recording'] and 'privado' not in str(meta)
        assert meta['Rounds'][0]['Name']=='PTV' and meta['Rounds'][1]['Prizes'][-1]['Reader']=='@exemplo'
        assert meta['Rounds'][1]['Prizes'][-1]['Origin']=='LOOK · Fácil'
        assert 'Reader' not in meta['Rounds'][1]['Prizes'][-2]
        assert 'Reader' not in rows[-1]
        # Passaram mais de oito segundos desde o preenchimento pelo portal.
        # Chegou agora a leitura correta da 6ª, sem republicar o resultado.
        proof.read(look,[(6,'0263','OCR')],'@live')
        proof.observe(info,True,'privado')
        assert proof.key!=proof.done and obs.count==1
        proof.retry_at=0
        proof.observe(info,True,'privado')
        proof.job.join(timeout=5)
        assert proof.done==proof.key and obs.count==2
        updated=json.loads(report.read_text('utf8'))['Rounds'][1]['Prizes'][-2]
        assert updated['Reader']=='@live' and updated['Origin']=='LOOK · Fácil' and updated['At']==1006
        proof.read(look,[(6,'0263','OCR')],'@live')
        proof.retry_at=0
        proof.observe(info,True,'privado')
        assert obs.count==2 and proof.done==proof.key
        keep=Path(tmp,'pessoal.json')
        keep.touch()
        for i in range(32):Path(tmp,f'{i:064x}.json').touch()
        trim(Path(tmp))
        assert keep.exists() and len(list(Path(tmp).glob('*.json')))==31


verificar_captura()
print('Programa · imagem válida, troca de cena, privacidade, origem, deduplicação e retenção OK')

def diagnostic_privacy():
    adapter=StudioOBS('http://127.0.0.1:18863')
    info={'prefs':{'Running':True,'Launch':False,'Port':4455,'Source':'Texto_Resultado'},
          'password':'só no perfil','scene':'espera','text':''}
    with patch('obsws_python.ReqClient') as client, patch.object(obs_updater.LOG,'warning') as log:
        client.return_value.get_scene_list.side_effect=[RuntimeError('dado externo') for _ in range(2)]
        for _ in range(2):
            assert adapter.sync(info)=='Verifique as fontes do OBS'
        assert log.call_count==1
        detail=str(log.call_args)
        assert 'dado externo' not in detail and 'só no perfil' not in detail
        assert 'prepare:' in detail and 'RuntimeError' in detail

diagnostic_privacy()


def desconexao_websocket():
    from websocket import WebSocketConnectionClosedException

    adapter = StudioOBS('http://127.0.0.1:18863')
    info = dict(prefs=dict(Running=True, Launch=False, Port=4455, Source='Texto_Resultado', Switch=True),
                password='', scene='espera', text='')
    with patch('obsws_python.ReqClient') as client, patch.object(adapter, 'prepare'), \
         patch.object(obs_updater.LOG, 'warning'):
        scene = client.return_value.get_current_program_scene
        scene.side_effect = WebSocketConnectionClosedException()
        assert adapter.sync(info) == 'Conexão com o OBS interrompida · reconectando'
        assert adapter.client is None and adapter.program is None
        scene.side_effect = None
        scene.return_value = SimpleNamespace(scene_name=SCENES['espera'])
        assert adapter.sync(info) == 'Conectado' and client.call_count == 2


def contrato_da_reprise():
    from unittest import TestCase
    from urllib.error import HTTPError, URLError
    from reprise_ocr import confirm_outage, program_image, verify_capture

    for current in [dict(scene_name='Externa'), dict(current_program_scene_name='Externa')]:
        ws = SimpleNamespace(get_current_program_scene=lambda: SimpleNamespace(**current))
        assert program_image(ws, None, None, None) is None

    url = 'http://127.0.0.1:18939'
    with patch('reprise_ocr.request', side_effect=URLError('conexão recusada')):
        confirm_outage(url, '')
    with patch('reprise_ocr.request', side_effect=HTTPError(url, 403, 'Origem inválida', {}, None)):
        with TestCase().assertRaisesRegex(RuntimeError, 'HTTP 403'):
            confirm_outage(url, '')

    manifest = Path(__file__).parent / 'fixtures/reprise/federal-look-20261223.json'
    recording = json.loads(manifest.read_text(encoding='utf-8'))
    rounds = []
    expected = {}
    for row in recording['rounds']:
        prizes = []
        for i, number in enumerate(row['Numbers'], 1):
            prizes.append(dict(Prize=i, Number=number, Origin='OCR', Reader=recording['channel']))
            expected[row['Name'], i] = number
        rounds.append(dict(Name=row['Name'], Time=row['Time'], Day=recording['day'], Prizes=prizes))
    proof = dict(Scene=SCENES['resultados'], Rounds=rounds, Streaming=False, Recording=False)
    verify_capture(proof, recording, expected)
    with TestCase().assertRaisesRegex(RuntimeError, 'cena'):
        verify_capture(dict(proof, Scene=SCENES['espera']), recording, expected)
    with TestCase().assertRaisesRegex(RuntimeError, 'horários'):
        verify_capture(dict(proof, Rounds=[rounds[0], dict(rounds[1], Time='17:20')]), recording, expected)
    with TestCase().assertRaisesRegex(RuntimeError, 'gravando'):
        verify_capture(dict(proof, Recording=True), recording, expected)
    # A contagem continua em 14 com o mesmo canal, mas o último prêmio se repete.
    rounds[1]['Prizes'][-1] = rounds[1]['Prizes'][-2]
    with TestCase().assertRaisesRegex(RuntimeError, 'gabarito'):
        verify_capture(proof, recording, expected)


desconexao_websocket()
contrato_da_reprise()
print('OBS v5 · queda do WebSocket, reconexão e identificação da cena na reprise OK')
