"""Resolve a live e mantém áudio e vídeo na mesma linha do tempo."""

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from threading import Event, Thread
from urllib.parse import urlsplit, urlunsplit

import config

TAXA_AUDIO = 16_000
SEM_LIVE = re.compile(
    r"not currently live|not live at the moment|live event will begin|"
    r"will begin in|this live event has ended|is offline|premieres in|"
    r"evento ao vivo come[cç]ar[áa]|n[aã]o est[aá] (?:ao vivo|transmitindo)|"
    r"(?:evento|transmiss[aã]o) ao vivo (?:terminou|foi encerrad[oa])",
    re.IGNORECASE,
)


class ErroCaptura(RuntimeError):
    pass


@dataclass(frozen=True)
class Entrada:
    url: str
    cabecalhos: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Midia:
    id: str
    entradas: tuple[Entrada, ...]
    local: bool = False
    title: str = ""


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


def executar_consulta(comando, *, timeout, parada=None, **opcoes):
    if parada is None:
        return subprocess.run(comando, capture_output=True, timeout=timeout, **opcoes)
    if parada.is_set():
        return None
    prazo = time.monotonic() + timeout
    with subprocess.Popen(comando, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opcoes) as processo:
        try:
            while not parada.is_set():
                restante = prazo - time.monotonic()
                if restante <= 0:
                    raise subprocess.TimeoutExpired(comando, timeout)
                try:
                    saida, erro = processo.communicate(timeout=min(restante, 0.25))
                except subprocess.TimeoutExpired:
                    continue
                return subprocess.CompletedProcess(comando, processo.returncode, saida, erro)
        finally:
            if processo.poll() is None:
                processo.kill()


def resolver(url, *, so_live=True, parada=None):
    comando = [
        sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
        "--no-warnings", "--skip-download", "--dump-single-json",
        "--socket-timeout", "8", "--extractor-retries", "0",
        "--js-runtimes", "deno", "--extractor-args", "youtube:lang=pt",
        "-f", "b[height<=720][protocol^=m3u8]/b[height<=720]/bv[height<=720]+ba/b/bv+ba",
        "--", url,
    ]
    try:
        proc = executar_consulta(comando, parada=parada, creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0,
                                 text=True, encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired as erro:
        raise ErroCaptura("O YouTube demorou para responder.") from erro
    if proc is None:
        return None
    if proc.returncode:
        if so_live and SEM_LIVE.search(proc.stderr):
            return None
        erro_texto = proc.stderr.lower()
        if any(s in erro_texto for s in ("403", "sign in", "not a bot", "faça login")):
            raise ErroCaptura("O YouTube restringiu esta consulta. Confira se a live é pública e abre normalmente.")
        if "no module named yt_dlp" in erro_texto:
            raise ErroCaptura("yt-dlp indisponível. Execute instalar.bat.")
        raise ErroCaptura("yt-dlp não conseguiu consultar o vídeo. Confira a URL, a rede e a versão do yt-dlp.")
    try:
        info = json.loads(proc.stdout)
        if so_live and info.get("live_status") != "is_live" and not info.get("is_live"):
            return None
        formatos = info.get("requested_formats") or [info]
        entradas = tuple(
            Entrada(formato["url"], formato.get("http_headers") or info.get("http_headers") or {})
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


def comando_ffmpeg(midia, *, apenas_video=False, com_audio=True, tempo_real=False):
    comando = [config.FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin"]
    entradas = midia.entradas if com_audio and not apenas_video else midia.entradas[:1]
    for entrada in entradas:
        if tempo_real and midia.local:
            comando += ["-re"]
        comando += entrada_ffmpeg(entrada, midia.local)
    comando += ["-map", "0:v:0", "-filter:v", f"fps={1 / config.INTERVALO_OCR}",
                "-c:v", "rawvideo", "-pix_fmt", "bgr24", "-threads:v", "1"]
    if apenas_video:
        comando += ["-an", "-frames:v", "1"]
    elif com_audio:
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
        return self.pipe.read(size)

    def seekable(self):
        return False


def capturar(midia, parada, *, apenas_video=False, com_audio=True, tempo_real=False):
    """Entrega quadros do PyAV. Fechar o iterador encerra também o FFmpeg."""
    import av

    try:
        processo = subprocess.Popen(
            comando_ffmpeg(midia, apenas_video=apenas_video, com_audio=com_audio, tempo_real=tempo_real),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except FileNotFoundError as erro:
        raise ErroCaptura("FFmpeg não encontrado. Execute instalar.bat ou ajuste FFMPEG.") from erro

    encerrado = Event()
    ultimo_quadro = time.monotonic()

    def vigiar():
        while not encerrado.wait(0.25):
            if parada.is_set() or time.monotonic() - ultimo_quadro > 25:
                if processo.poll() is None:
                    processo.kill()
                return

    vigia = Thread(target=vigiar, daemon=True)
    vigia.start()
    try:
        with av.open(FluxoAoVivo(processo.stdout), format="nut", options={"probesize": "65536", "analyzeduration": "1000000"}) as video:
            for quadro in video.decode():
                ultimo_quadro = time.monotonic()
                if parada.is_set():
                    break
                if quadro.time is not None:
                    yield quadro
        if not parada.is_set() and processo.wait(timeout=2):
            raise ErroCaptura("O FFmpeg perdeu o sinal ou encontrou um formato indisponível.")
    except (av.FFmpegError, subprocess.TimeoutExpired, OSError) as erro:
        if not parada.is_set():
            raise ErroCaptura("FFmpeg não recebeu vídeo e áudio legíveis. Confira a origem e a conexão.") from erro
    finally:
        encerrado.set()
        if processo.poll() is None:
            processo.kill()
        processo.stdout.close()
        processo.wait()
        vigia.join()
