"""Exercita o cliente obsws-python em um servidor de ensaio local v5."""
import json
from threading import Thread
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'motor'))
from obs_updater import StudioOBS, SCENES
from websockets.sync.server import serve

scenes=['Programa']
inputs={}
writes=[]
program='Programa'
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
        elif t=='GetInputSettings':res={k:inputs[args['inputName']][k] for k in ('inputKind','inputSettings')}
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
    assert obs.sync(info)=='Conectado'
    assert program==SCENES['resultados']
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
