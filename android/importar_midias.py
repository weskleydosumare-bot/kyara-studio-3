"""Copia somente as mídias reconhecidas dos APKs fornecidos para um build privado."""
import argparse
from pathlib import Path
from zipfile import ZipFile

ANIMALS = """aguia avestruz borboleta burro cabra cachorro camelo carneiro cavalo cobra
coelho elefante galo gato jacare leao macaco pavao peru porco tigre touro urso vaca veado""".split()
FILES = [f"animals/{name}.png" for name in ANIMALS] + [
    "espera.mp4", "resultados.mp4", "vinhetas/abertura.mp4", "vinhetas/encerramento.mp4",
]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("destino", type=Path)
    args = parser.parse_args()
    with ZipFile(args.apk) as apk:
        names = apk.namelist()
        for name in FILES:
            entry = "assets/kiara/" + name
            if names.count(entry) != 1 or apk.getinfo(entry).file_size > 4 << 20:
                parser.error(f"Mídia ausente ou inválida: {name}")
            data = apk.read(entry)
            if not (data.startswith(b"\x89PNG\r\n\x1a\n") if name.endswith(".png") else data[4:8] == b"ftyp"):
                parser.error(f"Formato inválido: {name}")
            target = args.destino / "kiara" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

if __name__ == "__main__":
    main()
