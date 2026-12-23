"""Carrega o OpenMP que acompanha CTranslate2 antes dos motores de OCR."""

import ctypes
import importlib.util
import os
from pathlib import Path

_diretorio_dll = None
_modulo_openmp = None


def preparar_voz():
    global _diretorio_dll, _modulo_openmp
    if os.name == "nt":
        spec = importlib.util.find_spec("ctranslate2")
        if spec is None or not spec.submodule_search_locations:
            raise RuntimeError("CTranslate2 ausente. Execute instalar.bat novamente.")
        pasta = Path(next(iter(spec.submodule_search_locations)))
        runtime = pasta / "libiomp5md.dll"
        if not runtime.is_file():
            raise RuntimeError("OpenMP ausente no pacote CTranslate2. Reinstale o ambiente de voz.")
        if _diretorio_dll is None:
            _diretorio_dll = os.add_dll_directory(str(pasta))
        if _modulo_openmp is None:
            _modulo_openmp = ctypes.WinDLL(str(runtime))
        # O símbolo da mensagem de erro deve existir no runtime carregado.
        getattr(_modulo_openmp, "__kmpc_end_masked")

    import ctranslate2
    from faster_whisper import WhisperModel

    return ctranslate2.__version__, WhisperModel
