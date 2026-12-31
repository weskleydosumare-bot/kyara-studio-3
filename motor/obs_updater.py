"""Conexão local com OBS WebSocket v5 e alerta após confirmação."""

import contextlib
import logging
import os
from pathlib import Path
import subprocess
import time

import config

LOG = logging.getLogger(__name__)


class OBSIndisponivel(RuntimeError):
    pass


def abrir_obs_portatil(executavel):
    executavel = executavel.resolve()
    processos = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
         "Get-CimInstance Win32_Process -Filter \"Name = 'obs64.exe'\" -ErrorAction Stop | "
         "ForEach-Object { $_.ExecutablePath }"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=8,
    )
    if any(Path(caminho) == executavel for caminho in processos.stdout.splitlines() if caminho):
        return
    subprocess.Popen([str(executavel), "--portable", "--multi"], cwd=executavel.parent)


def abrir_obs():
    if os.name != "nt":
        raise OBSIndisponivel("--abrir-obs está disponível no Windows.")
    portatil = config.PASTA.parent / "OBS PORTATIL" / "bin" / "64bit" / "obs64.exe"
    configurado = Path(config.OBS_EXECUTAVEL) if config.OBS_EXECUTAVEL else None
    if portatil.is_file() and (configurado is None or configurado.resolve() == portatil.resolve()):
        abrir_obs_portatil(portatil)
        return
    em_execucao = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/FO", "CSV", "/NH"],
        capture_output=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW, timeout=8,
    )
    if b'"obs64.exe"' in em_execucao.stdout.lower():
        return
    diretorios = (os.environ.get("ProgramW6432"), os.environ.get("ProgramFiles"),
                  os.environ.get("LOCALAPPDATA"))
    caminhos = [
        Path(base) / "obs-studio" / "bin" / "64bit" / "obs64.exe"
        for base in diretorios if base
    ]
    if configurado is not None:
        caminhos = [configurado]
    for caminho in caminhos:
        if caminho.is_file():
            try:
                subprocess.Popen([str(caminho)], cwd=caminho.parent)
                return
            except OSError as erro:
                raise OBSIndisponivel("Falha ao abrir OBS Studio. Confira OBS_EXECUTAVEL em config.py.") from erro
    raise OBSIndisponivel("OBS Studio não encontrado. Instale o OBS ou informe OBS_EXECUTAVEL em config.py.")

SCENES={'espera':'Kyara 3 | Espera','resultados':'Kyara 3 | Resultados'}
OBS_REQUEST_TIMEOUT=8
OBS_IDENTIFY_RETRY=15

def program_name(client):
    response=client.get_current_program_scene()
    return getattr(response, 'scene_name', None) or response.current_program_scene_name


class StudioOBS:
    def __init__(self,url):
        self.url=url
        self.client=None
        self.key=None
        self.program=None
        self.previous=None
        self.owned=None
        self.next_launch=0
        self.identify_retry_at=0
        self.identify_problem=''
        self.last_problem=None
        self.receipt=""
        self.checked=0

    def close(self):
        if self.client:
            with contextlib.suppress(Exception): self.client.disconnect()
        self.client=None
        self.program=None
        self.previous=None
        self.checked=0
        self.receipt=""

    def prepare(self,source):
        from obsws_python.error import OBSSDKRequestError
        c=self.client
        scenes={item['sceneName'] for item in c.get_scene_list().scenes}
        inputs={item['inputName']:item for item in c.send('GetInputList').inputs}
        size=c.get_video_settings()
        for path,scene in SCENES.items():
            if scene not in scenes:c.create_scene(scene)
            name='Tela '+scene
            settings=dict(url=self.url+'/'+path+'?placar=primeiros-do-dia',width=size.base_width,height=size.base_height,
                is_local_file=False,shutdown=False,restart_when_active=False,reroute_audio=True)
            if name not in inputs:c.create_input(scene,name,'browser_source',settings,True)
            else:
                if inputs[name]['inputKind']!='browser_source':raise OBSIndisponivel('Nome da fonte de navegador ocupado')
                current=c.get_input_settings(name).input_settings
                if any(current.get(k)!=v for k,v in settings.items()):c.set_input_settings(name,settings,True)
                items=c.send('GetSceneItemList',{'sceneName':scene}).scene_items
                if not any(i['sourceName']==name for i in items):c.create_scene_item(scene,name,True)
        if source not in inputs:
            kind=next(k for k in c.get_input_kind_list(False).input_kinds if k.startswith('text_gdiplus'))
            # O placar gráfico já exibe os números. GDI+ fica disponível para cenas próprias.
            c.create_input(SCENES['resultados'],source,kind,{'text':''},False)
        else:
            old=c.get_input_settings(source)
            if not old.input_kind.startswith('text_gdiplus') or old.input_settings.get('read_from_file'):
                raise OBSIndisponivel('Revise a fonte Texto GDI+')
        self.previous=c.get_input_settings(source).input_settings.get('text','')

    def sync(self,info):
        from obsws_python import ReqClient
        from obsws_python.error import OBSSDKError
        cfg=info['prefs']
        if not cfg['Running']:
            self.close()
            self.identify_retry_at=0
            return 'Pausado'
        if not cfg['Launch']:
            self.next_launch=0
        key=cfg['Port'],cfg['Source'],info['password'] or config.OBS_SENHA
        if self.key==key and time.monotonic()<self.identify_retry_at:
            return self.identify_problem
        try:
            if not self.client or self.key!=key:
                self.close()
                self.key=key
                self.identify_retry_at=0
                self.client=ReqClient(host='127.0.0.1',port=key[0],password=key[2],
                                      timeout=OBS_REQUEST_TIMEOUT)
                self.prepare(key[1])
            c=self.client
            scene=program_name(c)
            self.program=scene
            target=SCENES[info['scene']] if cfg['Switch'] else scene
            switching=scene!=target
            external_output=switching and scene not in SCENES.values() and (
                c.get_stream_status().output_active or c.get_record_status().output_active)
            if switching and not external_output:
                c.set_current_program_scene(target)
            text=info['text']
            suppressed=info.get('textSuppressed',False) and not config.MODO_PLACAR
            # Na volta à espera, só apague a última escrita da Kyara na mesma fonte.
            can_clear = self.owned == (key[0], key[1], self.previous)
            if can_clear and not text and not suppressed:
                current = c.get_input_settings(key[1]).input_settings.get('text', '')
                if current != self.previous:
                    self.previous = current
                    self.owned = None
                    can_clear = False
            if text != self.previous and (text or suppressed or can_clear):
                c.set_input_settings(key[1],{'text':text},True)
                self.previous = text
                self.owned = (key[0], key[1], text) if text else None
                if text and config.ALERTA_WAV and os.name=='nt' and (config.MODO_PLACAR or
                    0<=info.get('now',0)-info.get('latest',0)<4000):
                    import winsound
                    with contextlib.suppress(RuntimeError):
                        winsound.PlaySound(config.ALERTA_WAV,winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
            if self.checked<=time.monotonic() or getattr(self,'last_text',None)!=text:
                actual=c.get_input_settings(key[1]).input_settings.get('text','')
                if (text or suppressed) and actual!=text:raise OBSIndisponivel('Revise a fonte Texto GDI+')
                self.receipt='GDI+ verificado' if text else 'GDI+ disponível'
                self.last_text=text
                self.checked=time.monotonic()+15
            if external_output:
                return 'Conectado · cena externa ativa'
            if switching:
                # Uma transição pode levar mais de um ciclo. Confirmar a leitura de retorno.
                self.program=program_name(c)
                if self.program!=target:
                    return 'Aguardando a troca do Programa'
            self.last_problem=None
            return 'Conectado'
        except OBSIndisponivel as ex:
            self.close()
            return str(ex)
        except Exception as ex:
            identify_problem=''
            if self.client is None and isinstance(ex,OBSSDKError):
                message=str(ex)
                if 'no password provided' in message:
                    identify_problem='Informe a senha em OBS e ajustes'
                elif message.startswith('failed to identify client with the server'):
                    identify_problem='Falha na identificação do OBS · confira a senha'
                if identify_problem:
                    self.identify_problem=identify_problem
                    self.identify_retry_at=time.monotonic()+OBS_IDENTIFY_RETRY
            if isinstance(ex,ConnectionRefusedError) and cfg['Launch'] and time.monotonic()>=self.next_launch:
                self.next_launch=time.monotonic()+15
                try:abrir_obs()
                except (OBSIndisponivel,OSError,subprocess.SubprocessError) as launch_error:
                    LOG.warning('OBS: %s',type(launch_error).__name__)
                self.close()
                return 'Aguardando OBS · abertura automática'
            # Não gravar o pedido, nome de fontes externas, senha ou texto da exceção.
            trace=ex.__traceback__
            frames=[]
            while trace:
                if trace.tb_frame.f_code.co_filename==__file__:
                    frames.append(f'{trace.tb_frame.f_code.co_name}:{trace.tb_lineno}')
                trace=trace.tb_next
            code=getattr(ex,'code',None)
            failure=(type(ex).__name__,code if isinstance(code,int) else '-', '/'.join(frames))
            if failure!=self.last_problem:
                LOG.warning('OBS · %s · código %s · %s',*failure)
                self.last_problem=failure
            problem=identify_problem or (
                'Verifique as fontes do OBS' if self.client else 'Aguardando OBS · confira porta e senha'
            )
            self.close()
            return problem
