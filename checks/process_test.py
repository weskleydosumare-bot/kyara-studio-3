"""No Windows, confirma que cancelar ou encerrar a consulta elimina os filhos."""
import ctypes
from ctypes import wintypes
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'motor'))
from stream_capture import executar_consulta,encerrar_consultas

def test_capture_worker():
    """Simula a saída ou parada do escritor sobre a memória real da captura."""
    import io
    import queue
    from types import SimpleNamespace
    from unittest.mock import Mock, patch
    import capture_worker as worker
    import stream_capture as stream

    for case in ('parcial','último íntegro','parado','progredindo','cancelado'):
        block=worker.SharedMemory(create=True,size=worker.HEADER+6)
        try:
            def write(count,partial=False):
                worker.VIDEO.pack_into(block.buf,0,2*count-int(partial),1,1,3,0,1.,2.,count,0)
            write(1,case=='parcial')
            block.buf[worker.HEADER:worker.HEADER+3]=b'abc'
            process=Mock()
            process.stdin=io.StringIO()
            process.stdout=io.StringIO(json.dumps(dict(memory=block.name,frame_bytes=3))+'\n')
            process.poll.return_value=1 if case in ('parcial','último íntegro') else None
            finished=Event()
            stop=Event()
            video=queue.Queue()
            notices=[]
            clock=SimpleNamespace(now=0)
            clock.monotonic=lambda:clock.now
            def advance(_):
                clock.now+=1
                assert clock.now<70,'O supervisor ficou preso após a perda do vídeo'
                if case=='progredindo' and clock.now%10==0:
                    write(1+clock.now//10)
                    if clock.now==40:process.poll.return_value=0
                if case=='cancelado':stop.set()
            with patch.object(stream,'iniciar_processo',return_value=process), \
                 patch.object(worker,'time',clock),patch.object(stop,'wait',advance):
                worker.feed(stream.Midia('TEST_12-345',()),video,queue.Queue(),stop,
                            com_audio=False,finished=finished,notify=lambda *v:notices.append(v))
            assert finished.is_set() and process.stdin.closed and process.stdout.closed,case
            if case=='parcial':
                assert video.empty() and clock.now==0,case
            else:
                assert video.get_nowait()[0].tobytes()==b'abc',case
            if case=='parado':
                assert stream.TEMPO_SEM_VIDEO<=clock.now<=stream.TEMPO_SEM_VIDEO+3
                assert len(notices)==1 and notices[0][0]=='youtube'
            else:
                assert not notices,case
            if case=='progredindo':assert video.qsize()==4 and clock.now==40
        finally:
            block.close()
            block.unlink()


test_capture_worker()
print('Captura isolada libera quadros interrompidos, preserva vídeo ativo e respeita cancelamento.')

if os.name!='nt':
    print('Árvore de processos: teste nativo reservado ao Windows.')
    sys.exit(0)

kernel=ctypes.WinDLL('kernel32',use_last_error=True)
kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
kernel.OpenProcess.restype=wintypes.HANDLE
kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
kernel.WaitForSingleObject.restype=wintypes.DWORD
kernel.CloseHandle.argtypes=[wintypes.HANDLE]

def alive(pid):
    handle=kernel.OpenProcess(0x100000,False,pid)
    if not handle:return False
    try:return kernel.WaitForSingleObject(handle,0)==258
    finally:kernel.CloseHandle(handle)

with tempfile.TemporaryDirectory() as folder:
    for mode in ['cancelar','timeout','encerrar']:
        path=Path(folder)/(mode+'.json')
        code="import pathlib,subprocess,sys,time,json,os;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);f=pathlib.Path(sys.argv[1]);t=f.with_suffix('.tmp');t.write_text(json.dumps([os.getpid(),p.pid]));t.replace(f);time.sleep(60)"
        stop=Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            job=pool.submit(executar_consulta,[sys.executable,'-c',code,str(path)],timeout=4 if mode=='timeout' else 30,parada=stop)
            limit=time.monotonic()+8
            while not path.exists() and time.monotonic()<limit:time.sleep(.05)
            assert path.exists(),'O processo de teste não iniciou'
            ids=json.loads(path.read_text())
            assert all(alive(pid) for pid in ids)
            if mode=='cancelar':stop.set()
            if mode=='encerrar':encerrar_consultas()
            try:
                result=job.result(timeout=12)
                assert mode!='timeout','A consulta não respeitou o prazo'
                if mode=='cancelar':assert result is None
            except subprocess.TimeoutExpired:
                assert mode=='timeout'
            assert all(not alive(pid) for pid in ids),(mode,ids)
        print('Consulta e filhos encerrados:',mode,flush=True)
