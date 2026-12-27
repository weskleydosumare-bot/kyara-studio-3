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
