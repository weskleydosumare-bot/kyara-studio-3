"""Resolve a live e mantém áudio e vídeo na mesma linha do tempo."""

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from threading import Event, Thread, Lock
from urllib.parse import urlsplit, urlunsplit

import config

TAXA_AUDIO = 16_000
TEMPO_PRIMEIRO_QUADRO = 18
TEMPO_SEM_VIDEO = 15
SEM_LIVE = re.compile(
    r"not currently live|not live at the moment|live event will begin|"
    r"will begin in|this live event has ended|is offline|premieres in|"
    r"evento ao vivo come[cç]ar[áa]|n[aã]o est[aá] (?:ao vivo|transmitindo)|"
    r"(?:evento|transmiss[aã]o) ao vivo (?:terminou|foi encerrad[oa])",
    re.IGNORECASE,
)
FIM_LIVE = re.compile(
    r"(?:live event|live stream|livestream) has ended|"
    r"(?:evento|transmiss[aã]o) ao vivo (?:terminou|foi encerrad[oa])",
    re.IGNORECASE,
)
HTTP_RESTRITO = re.compile(
    r"\b(?:http(?:/\d(?:\.\d+)?)?(?:\s+(?:error|status(?:\s+code)?))?|"
    r"server returned)[\s:]+(403|429)\b",
    re.IGNORECASE,
)
TUNEL_RESTRITO = re.compile(
    r"\btunnel connection failed(?::|,\s*response)\s*(403|429)\b",
    re.IGNORECASE,
)
VERIFICACAO_ACESSO = re.compile(r"\b(?:sign in|not a bot|fa[çc]a login)\b", re.IGNORECASE)
LIMITE_CONSULTAS = re.compile(r"\btoo many requests\b", re.IGNORECASE)


class ErroCaptura(RuntimeError):
    pass


class TempoConsultaYouTube(ErroCaptura):
    pass


class ConsultaYouTubeRestrita(ErroCaptura):
    """A fonte recusou acesso ao vídeo."""


class VerificacaoYouTubeNecessaria(ConsultaYouTubeRestrita):
    """O YouTube pediu verificação de acesso antes da reprodução."""


class EntregaVideoRestrita(ErroCaptura):
    """O Leitor tem um vídeo, mas a fonte não entregou quadros."""


class SinalDeVideoPerdido(ErroCaptura):
    pass


class TransmissaoEncerrada(ErroCaptura):
    pass


_consultas = set()
_consulta_lock = Lock()
_encerrar_lock = Lock()
_fechando = False


def iniciar_processo(comando, **opcoes):
    with _consulta_lock:
        if _fechando:
            raise ErroCaptura("O leitor está encerrando as consultas.")
        processo = subprocess.Popen(comando, **opcoes)
        _consultas.add(processo)
        return processo


def encerrar_processo(processo):
    if processo.poll() is None:
        if os.name == "nt":
            # O python.exe do venv redireciona para outro processo. Kill apenas
            # no redirecionador deixa Python e Deno consumindo recursos.
            try:
                subprocess.run(
                    [os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "taskkill.exe"),
                     "/PID", str(processo.pid), "/T", "/F"],
                    capture_output=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        if processo.poll() is None:
            processo.kill()


def retirar_processo(processo):
    with _consulta_lock:
        _consultas.discard(processo)


def encerrar_consultas():
    global _fechando
    # Outros threads que recebem 403 aguardam a limpeza antes de os._exit.
    with _encerrar_lock:
        with _consulta_lock:
            _fechando = True
            processos = list(_consultas)
        for processo in processos:
            encerrar_processo(processo)


@dataclass(frozen=True)
class Entrada:
    url: str
    cabecalhos: dict[str, str] = field(default_factory=dict)
    protocolo: str = ""


@dataclass(frozen=True)
class Midia:
    id: str
    entradas: tuple[Entrada, ...]
    local: bool = False
    title: str = ""
    announced: bool = False
    browser: bool = False


def url_da_live(url):
    parsed = urlsplit(url.strip())
    if parsed.scheme != "https" or parsed.hostname not in {
        "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be",
    }:
        raise ValueError("Informe uma URL HTTPS de canal ou vídeo do YouTube em URL_LIVE.")
    path = parsed.path.rstrip("/")
    partes = path.strip("/").split("/")
    inicio_canal = (
        1 if partes[0].startswith("@")
        else 2 if partes[0] in {"channel", "c", "user"}
        else 0
    )
    if inicio_canal and len(partes) >= inicio_canal:
        path = "/" + "/".join(partes[:inicio_canal]) + "/live"
        return urlunsplit(("https", parsed.netloc, path, "", ""))
    if not path:
        raise ValueError("A URL precisa apontar para um canal ou vídeo específico.")
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def url_do_video(video):
    if re.fullmatch(r"[-_a-zA-Z0-9]{11}", video or ""):
        return "https://www.youtube.com/watch?v=" + video


def executar_consulta(comando, *, timeout, parada=None, check=False, **opcoes):
    if parada is not None and parada.is_set():
        return None
    prazo = time.monotonic() + timeout
    with iniciar_processo(comando, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opcoes) as processo:
        try:
            while parada is None or not parada.is_set():
                restante = prazo - time.monotonic()
                if restante <= 0:
                    raise subprocess.TimeoutExpired(comando, timeout)
                try:
                    saida, erro = processo.communicate(timeout=min(restante, 0.25))
                except subprocess.TimeoutExpired:
                    continue
                resultado = subprocess.CompletedProcess(comando, processo.returncode, saida, erro)
                if check:
                    resultado.check_returncode()
                return resultado
        finally:
            encerrar_processo(processo)
            retirar_processo(processo)


def recusa_consulta_youtube(erro):
    if tunel := TUNEL_RESTRITO.search(erro):
        return ConsultaYouTubeRestrita(f"O proxy restringiu a consulta ao YouTube (HTTP {tunel[1]}).")
    if VERIFICACAO_ACESSO.search(erro):
        return VerificacaoYouTubeNecessaria("O YouTube restringiu esta consulta (verificação de acesso).")
    if http := HTTP_RESTRITO.search(erro):
        return ConsultaYouTubeRestrita(f"O YouTube restringiu esta consulta (HTTP {http[1]}).")
    if LIMITE_CONSULTAS.search(erro):
        return ConsultaYouTubeRestrita("O YouTube restringiu esta consulta (limite de consultas).")


def resolver(url, *, so_live=True, parada=None, confirmar_fim=False):
    comando = [
        sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
        "--no-warnings", "--skip-download", "--dump-single-json",
        "--socket-timeout", "6", "--extractor-retries", "0", "--retries", "0",
        "--js-runtimes", "deno", "--extractor-args", "youtube:lang=pt",
        "-f", "b[height<=720][protocol^=m3u8]/b[height<=720]/bv[height<=720]+ba/b/bv+ba",
        "--", url,
    ]
    try:
        proc = executar_consulta(comando, parada=parada, creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0,
                                 text=True, encoding="utf-8", errors="replace", timeout=22)
    except subprocess.TimeoutExpired as erro:
        raise TempoConsultaYouTube("O YouTube demorou para responder.") from erro
    if proc is None:
        return None
    if proc.returncode:
        erro_texto = proc.stderr.lower()
        if recusa := recusa_consulta_youtube(erro_texto):
            raise recusa
        if so_live and confirmar_fim and FIM_LIVE.search(proc.stderr):
            raise TransmissaoEncerrada("A live foi encerrada na fonte.")
        if so_live and SEM_LIVE.search(proc.stderr):
            return None
        if any(s in erro_texto for s in ("timed out", "timeout", "tempo limite")):
            raise TempoConsultaYouTube("A conexão com o YouTube excedeu o tempo limite.")
        if "no module named yt_dlp" in erro_texto:
            raise ErroCaptura("yt-dlp indisponível. Execute instalar.bat.")
        raise ErroCaptura("yt-dlp não conseguiu consultar o vídeo. Confira a URL, a rede e a versão do yt-dlp.")
    try:
        info = json.loads(proc.stdout)
        live_status = info.get("live_status")
        is_live = live_status == "is_live" if live_status else info.get("is_live")
        if so_live and not is_live:
            ended = live_status in ("post_live", "was_live") if live_status else info.get("was_live") is True
            if confirmar_fim and ended and url == url_do_video(info.get("id")):
                raise TransmissaoEncerrada("A live foi encerrada na fonte.")
            return None
        formatos = info.get("requested_formats") or [info]
        entradas = tuple(
            Entrada(formato["url"], formato.get("http_headers") or info.get("http_headers") or {},
                    formato.get("protocol") or "")
            for formato in formatos
        )
        if len(entradas) not in (1, 2) or any(urlsplit(i.url).scheme not in ("http", "https") for i in entradas):
            raise ValueError("Formato inesperado")
        return Midia(info["id"], entradas, title=info.get("title",""))
    except (ValueError, KeyError, TypeError, AttributeError) as erro:
        raise ErroCaptura("O YouTube não retornou formatos de vídeo compatíveis.") from erro


def entrada_ffmpeg(entrada, local=False):
    args = []
    if not local:
        args += ["-rw_timeout", "12000000"]
        cabecalhos = "".join(
            f"{nome}: {valor}\r\n"
            for nome, valor in entrada.cabecalhos.items()
            if re.fullmatch(r"[\w-]+", nome) and "\r" not in valor and "\n" not in valor
        )
        if cabecalhos:
            args += ["-headers", cabecalhos]
    return args + ["-i", entrada.url]


def entrada_hls(entrada):
    return (entrada.protocolo.startswith("m3u8")
            or urlsplit(entrada.url).path.lower().endswith(".m3u8"))


def suporta_previa_hls(midia):
    if midia is None or midia.local or not midia.entradas:
        return False
    return entrada_hls(midia.entradas[0])


@lru_cache(maxsize=4)
def suporta_repetir_segmento(ffmpeg):
    try:
        ajuda = executar_consulta(
            [ffmpeg, "-hide_banner", "-h", "demuxer=hls"], timeout=3,
            text=True, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.TimeoutExpired, ErroCaptura):
        return False
    return ajuda.returncode == 0 and bool(re.search(r"(?m)^\s*-seg_max_retry\s", ajuda.stdout))


def comando_ffmpeg(midia, *, apenas_video=False, com_audio=True, tempo_real=False, previa_hls=False):
    comando = [config.FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if previa_hls and not suporta_previa_hls(midia):
        raise ErroCaptura("Prévia de baixa latência indisponível para este formato.")
    entradas = midia.entradas if com_audio and not (apenas_video or previa_hls) else midia.entradas[:1]
    for entrada in entradas:
        if tempo_real and midia.local:
            comando += ["-re"]
        if not midia.local and entrada_hls(entrada):
            # Decodificar poucos quadros em paralelo evita esperar além do
            # segmento disponível para entregar o primeiro quadro ao leitor.
            comando += ["-live_start_index", "-1", "-threads", "2"]
            repetir = getattr(config, "_REPETIR_SEGMENTO_HLS", None)
            if repetir is None:
                repetir = suporta_repetir_segmento(config.FFMPEG)
            if repetir:
                comando += ["-seg_max_retry", "1"]
        comando += entrada_ffmpeg(entrada, midia.local)
    fps = 2 if previa_hls else 1 / config.INTERVALO_OCR
    comando += ["-map", "0:v:0", "-filter:v", f"fps={fps}",
                "-c:v", "rawvideo", "-pix_fmt", "bgr24", "-threads:v", "1"]
    if apenas_video:
        comando += ["-an", "-frames:v", "1"]
    elif com_audio and not previa_hls:
        indice_audio = len(entradas) - 1
        comando += ["-map", f"{indice_audio}:a:0?", "-c:a", "pcm_s16le",
                    "-ar", str(TAXA_AUDIO), "-ac", "1"]
    else:
        comando += ["-an"]
    return comando + ["-f", "nut", "-flush_packets", "1", "pipe:1"]


class FluxoAoVivo:
    """Pipe sequencial. No Windows, o descritor pode anunciar seek sem suportá-lo."""
    def __init__(self, pipe):
        self.pipe = pipe

    def read(self, size=-1):
        # Entrega os bytes já disponíveis no pipe sem esperar encher o buffer.
        return self.pipe.read1(size)

    def seekable(self):
        return False


def capturar(midia, parada, *, apenas_video=False, com_audio=True, tempo_real=False, previa_hls=False):
    """Entrega quadros do PyAV e encerra a fonte quando o iterador fecha."""
    if midia.browser:
        from chrome_player import capturar_chrome
        yield from capturar_chrome(midia.id, parada)
        return

    import av

    try:
        processo = iniciar_processo(
            comando_ffmpeg(midia, apenas_video=apenas_video, com_audio=com_audio,
                           tempo_real=tempo_real, previa_hls=previa_hls),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except FileNotFoundError as erro:
        raise ErroCaptura("FFmpeg não encontrado. Execute instalar.bat ou ajuste FFMPEG.") from erro

    encerrado = Event()
    sem_video = Event()
    prazo_video = time.monotonic() + TEMPO_PRIMEIRO_QUADRO
    ultima_recusa = None

    def observar_erros():
        nonlocal ultima_recusa
        for trecho in iter(lambda: processo.stderr.readline(4096), b""):
            if not midia.local:
                recusa = HTTP_RESTRITO.search(trecho.decode("utf-8", errors="replace"))
                if recusa:
                    ultima_recusa = recusa[1], time.monotonic()

    def vigiar():
        while not encerrado.wait(0.25):
            if parada.is_set() or time.monotonic() >= prazo_video:
                if not parada.is_set():
                    sem_video.set()
                if processo.poll() is None:
                    processo.kill()
                return

    vigia = Thread(target=vigiar, daemon=True)
    erros = Thread(target=observar_erros, daemon=True)
    vigia.start()
    erros.start()
    falha = None
    status = 0
    try:
        with av.open(FluxoAoVivo(processo.stdout), format="nut", options={"probesize": "65536", "analyzeduration": "1000000"}) as video:
            for quadro in video.decode():
                if parada.is_set():
                    break
                if quadro.time is not None:
                    if isinstance(quadro, av.VideoFrame):
                        prazo_video = time.monotonic() + TEMPO_SEM_VIDEO
                    yield quadro
        if not parada.is_set():
            status = processo.wait(timeout=2)
    except (av.FFmpegError, subprocess.TimeoutExpired, OSError) as erro:
        falha = erro
    finally:
        encerrado.set()
        encerrar_processo(processo)
        processo.stdout.close()
        processo.wait()
        retirar_processo(processo)
        vigia.join()
        erros.join()
        processo.stderr.close()
    if parada.is_set():
        return
    if ultima_recusa and (falha is not None or sem_video.is_set() or status):
        codigo, recusado_em = ultima_recusa
        if time.monotonic() - recusado_em <= max(TEMPO_PRIMEIRO_QUADRO, TEMPO_SEM_VIDEO) + 2:
            raise EntregaVideoRestrita(f"A entrega do vídeo respondeu HTTP {codigo}.") from falha
    if sem_video.is_set():
        raise SinalDeVideoPerdido("O YouTube parou de entregar quadros de vídeo.") from falha
    if falha is not None:
        raise ErroCaptura("FFmpeg não recebeu vídeo e áudio legíveis. Confira a origem e a conexão.") from falha
    if status:
        raise ErroCaptura("O FFmpeg perdeu o sinal ou encontrou um formato indisponível.")
