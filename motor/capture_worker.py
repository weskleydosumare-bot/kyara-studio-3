"""Captura independente da inferência no Windows, com último quadro em memória."""
import json,os,queue,struct,subprocess,sys,threading,time
from dataclasses import asdict
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path

VIDEO=struct.Struct('<QIIIIddQI')
U64=struct.Struct('<Q')
META=struct.Struct('<dQ')
HEADER=128
AUDIO_SAMPLES=48000
AUDIO_BYTES=AUDIO_SAMPLES*4


def feed(media,video,audio,stop,*,com_audio,finished,notify,preview_file=None,preview=None):
    import config,numpy as np
    from stream_capture import (
        TEMPO_PRIMEIRO_QUADRO, TEMPO_SEM_VIDEO, encerrar_processo, entrada_hls,
        iniciar_processo, retirar_processo, suporta_repetir_segmento,
    )
    repetir_segmento = (
        not media.local and any(entrada_hls(entrada) for entrada in media.entradas)
        and suporta_repetir_segmento(config.FFMPEG)
    )
    if stop.is_set():
        finished.set()
        return
    process=iniciar_processo([sys.executable,'-I',str(Path(__file__).resolve())],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        text=True,encoding='utf8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    memory=None;frame_bytes=0;last_video=last_audio=0
    opened=threading.Event()
    restricted=threading.Event()
    def messages():
        nonlocal memory,frame_bytes
        try:
            for line in process.stdout:
                item=json.loads(line)
                if 'memory' in item:
                    memory=SharedMemory(name=item['memory'])
                    frame_bytes=item['frame_bytes']
                    process.stdin.write('ready\n');process.stdin.flush()
                    opened.set()
                elif 'key' in item and not stop.is_set():
                    if item['key']=='videoRestricted':restricted.set()
                    notify(item['key'],item['value'])
        except (OSError,ValueError):pass
        finally:opened.set()
    reader=threading.Thread(target=messages,daemon=True)
    try:
        process.stdin.write(json.dumps(dict(media=asdict(media),audio=com_audio,ffmpeg=config.FFMPEG,
            interval=config.INTERVALO_OCR,repetir_segmento=repetir_segmento,
            preview=str(preview_file) if preview_file else ''))+'\n')
        process.stdin.flush();reader.start()
        deadline=time.monotonic()+30
        while not stop.is_set() and not opened.wait(.05) and time.monotonic()<deadline:pass
        if memory is None:
            if not stop.is_set() and not restricted.is_set():
                notify('youtube','Captura indisponível · nova tentativa')
            return
        # A vigilância do FFmpeg fica no filho. Se o próprio filho travar,
        # só o avanço do vídeo na memória compartilhada comprova progresso.
        limite = TEMPO_SEM_VIDEO + 2
        if com_audio and len(media.entradas) > 1:
            # feed_local pode reabrir apenas a faixa de vídeo.
            limite += TEMPO_PRIMEIRO_QUADRO
        prazo = time.monotonic() + limite
        while not stop.is_set():
            # Consulte antes de ler para ainda entregar o último quadro íntegro.
            saiu = process.poll() is not None
            values=VIDEO.unpack_from(memory.buf)
            seq,h,w,c,slot,pts,at,count,ended=values
            if count>last_video and not seq%2:
                frame=np.ndarray((h,w,c),dtype=np.uint8,buffer=memory.buf,
                    offset=HEADER+slot*frame_bytes).copy()
                if U64.unpack_from(memory.buf)[0]==seq:
                    if preview_file is None and preview is not None:preview(frame)
                    if video.full():
                        try:video.get_nowait()
                        except queue.Empty:pass
                    video.put((frame,pts,at))
                    last_video=count
                    prazo = time.monotonic() + limite
            aseq=U64.unpack_from(memory.buf,56)[0]
            if com_audio and not aseq%2:
                blocks=[]
                for slot in (0,1):
                    pts,number=META.unpack_from(memory.buf,96+slot*16)
                    if number>last_audio:
                        block=np.ndarray((AUDIO_SAMPLES,),dtype=np.float32,buffer=memory.buf,
                            offset=HEADER+2*frame_bytes+slot*AUDIO_BYTES).copy()
                        blocks.append((number,block,pts))
                if U64.unpack_from(memory.buf,56)[0]==aseq:
                    for number,block,pts in sorted(blocks,key=lambda b:b[0]):
                        if not audio.full():audio.put((block,pts))
                        last_audio=number
            # Se o filho saiu entre a gravação do contador e a confirmação
            # (sequência ímpar), o quadro parcial nunca ficará disponível.
            if ended or saiu:break
            if time.monotonic() >= prazo:
                notify('youtube','Captura sem novos quadros · reconectando')
                break
            stop.wait(.025)
    finally:
        try:
            try:process.stdin.close()
            except OSError:pass
            try:process.wait(timeout=2)
            except subprocess.TimeoutExpired:encerrar_processo(process)
            process.wait()
            if reader.ident is not None:reader.join(timeout=1)
            process.stdout.close();retirar_processo(process)
        finally:
            try:
                if memory:memory.close()
            finally:finished.set()


def child():
    import numpy as np
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import main,config
    from preview import Previa
    from stream_capture import Entrada,Midia,ErroCaptura,suporta_previa_hls
    settings=json.loads(sys.stdin.readline())
    data=settings['media'];data['entradas']=tuple(Entrada(**i) for i in data['entradas'])
    config.FFMPEG=settings['ffmpeg'];config.INTERVALO_OCR=settings['interval']
    config._REPETIR_SEGMENTO_HLS=settings['repetir_segmento']
    stop=threading.Event();attached=threading.Event();memory=None;frame_bytes=0;vcount=acount=0
    def closed():
        pending=b''
        try:
            while True:
                data=os.read(sys.stdin.fileno(),4096)
                if not data:break
                pending+=data
                while b'\n' in pending:
                    line,pending=pending.split(b'\n',1)
                    if line.strip()==b'ready':attached.set()
        finally:stop.set()
    controller=threading.Thread(target=closed,daemon=True)
    controller.start()
    def tell(key,value,**kwargs):
        print(json.dumps(dict(key=key,value=value)),flush=True)
    class Frames:
        def full(self):return False
        def put(self,item):
            nonlocal memory,frame_bytes,vcount
            frame,pts,at=item
            if memory is None:
                frame_bytes=frame.nbytes
                if frame_bytes>4096*2160*3:raise ErroCaptura('Resolução fora do limite de captura')
                memory=SharedMemory(create=True,size=HEADER+2*frame_bytes+2*AUDIO_BYTES)
            if frame.nbytes>frame_bytes:raise ErroCaptura('A resolução mudou · reconectando o vídeo')
            vcount+=1;slot=vcount%2;seq=2*vcount
            U64.pack_into(memory.buf,0,seq-1)
            target=np.ndarray(frame.shape,dtype=np.uint8,buffer=memory.buf,offset=HEADER+slot*frame_bytes)
            target[:]=frame
            VIDEO.pack_into(memory.buf,0,seq-1,*frame.shape,slot,pts,at,vcount,0)
            U64.pack_into(memory.buf,0,seq)
            if vcount==1:
                print(json.dumps(dict(memory=memory.name,frame_bytes=frame_bytes)),flush=True)
    class Audio:
        def full(self):return False
        def put(self,item):
            nonlocal acount
            if memory is None:return
            block,pts=item;acount+=1;slot=acount%2;seq=2*acount
            U64.pack_into(memory.buf,56,seq-1)
            target=np.ndarray((AUDIO_SAMPLES,),dtype=np.float32,buffer=memory.buf,
                offset=HEADER+2*frame_bytes+slot*AUDIO_BYTES)
            target[:]=block
            META.pack_into(memory.buf,96+slot*16,pts,acount)
            U64.pack_into(memory.buf,56,seq)
    media=Midia(**data)
    preview_workers=[]
    preview_frame=None
    if settings['preview']:
        target=Path(settings['preview'])
        preview=Previa(lambda frame:main.save_preview(frame,'',target=target))
        preview_frame=preview.receber
        preview_workers.append(threading.Thread(target=preview.mostrar,args=(stop,),daemon=True))
        if suporta_previa_hls(media):
            preview_workers.append(threading.Thread(target=preview.acompanhar_hls,args=(media,stop),daemon=True))
        for worker in preview_workers:worker.start()
    try:
        main.feed_local(media,Frames(),Audio(),stop,com_audio=settings['audio'],
                        notify=tell,preview=preview_frame)
    except Exception as exc:tell('youtube','Falha de captura · '+type(exc).__name__)
    finally:
        if memory:
            struct.pack_into('<I',memory.buf,48,1)
            attached.wait(5)
            stop.wait(5)
        stop.set()
        for worker in preview_workers:worker.join(timeout=1)
        controller.join(timeout=1)
        if memory:memory.close();memory.unlink()


if __name__=='__main__':child()
