"""Confere o Tesseract de reserva nos seis canais, na dupla JB e na reprise real."""

import argparse
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from ocr_test import CHANNELS, FED, JB_RIGHT, LOOK, NUMBERS, RIO, jb_novo, table
from board import Board, FEDERAL, JB_LOOK, JB_RIO, LAYOUTS, PAIRED, XERIFAO_HEADINGS, animal, number_text
import ocr_retry
from ocr_retry import prepare_crop, recognize_digits


def boards():
    # Só os recortes geométricos são necessários. O ensaio independe dos pesos do Paddle.
    reader = Board.__new__(Board)
    for channel, name in enumerate(CHANNELS):
        for slot in (RIO, LOOK, FED):
            image, _, numbers = table(channel, slot, model=True)
            if channel == 5:
                # A grade central do Xerifão vem após os títulos e a primeira grade.
                first = len(XERIFAO_HEADINGS) + 14
                cells = reader.sixth_boxes(image, None)[first:first+14]
            else:
                layout = LAYOUTS[channel]
                if slot == FED:
                    layout = FEDERAL[channel]
                elif slot == LOOK:
                    layout = PAIRED.get(channel, layout)
                cells = reader.boxes(image, layout)[1:]
            yield f"{name} · {slot['Name']}", cells, numbers, slot == FED

    image, _ = jb_novo(model=True)
    yield 'JB · Rio', reader.boxes(image, JB_RIO)[1:], NUMBERS, False
    yield 'JB · LOOK', reader.boxes(image, JB_LOOK)[1:], JB_RIGHT, False


def replay(executable):
    """Compara todos os prêmios e grupos do quadro de referência."""
    fixture = Path(__file__).parent / 'fixtures' / 'reprise' / 'federal-look-20261223.json'
    manifest = json.loads(fixture.read_text(encoding='utf-8'))
    image = cv2.imdecode(np.fromfile(fixture.with_name(manifest['frame']), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('Não foi possível abrir o quadro da reprise.')
    channel = CHANNELS.index(manifest['channel'])
    reader = Board.__new__(Board)
    for slot in manifest['rounds']:
        layout = FEDERAL[channel] if slot['Name'] == 'FEDERAL' else PAIRED[channel]
        crops = [prepare_crop(box) for box in reader.boxes(image, layout)[1:]]
        expected = [item for number in slot['Numbers'] for item in (number, f'{animal(number):02d}')]
        detected = [value for value, _ in recognize_digits(executable, crops)]
        if detected != expected:
            raise AssertionError(f"{slot['Name']} · esperado {expected}, Tesseract leu {detected}")
        print(f"Tesseract · {slot['Name']} · {len(detected)} células conferidas")


def synthetic(executable):
    counts = Counter()
    correct = Counter()
    failures = []

    def check(label, kind, expected, detected):
        counts[kind] += 1
        if detected == expected:
            correct[kind] += 1
        else:
            failures.append(f'{label} · {kind} · esperado {expected}, obtido {detected!r}')

    for label, cells, numbers, federal in boards():
        detected = recognize_digits(executable, [prepare_crop(cell) for cell in cells])
        if len(detected) != 2 * len(numbers):
            raise AssertionError(f'{label} · o Tesseract retornou {len(detected)} células')
        for position, expected in enumerate(numbers, 1):
            number, group = detected[2 * position - 2:2 * position]
            slot = f'{label} · {position}º'
            parsed = number_text(number[0], position, federal)
            check(slot, 'prêmio', expected, parsed or f'formato inválido ({number[0]})')
            check(slot, 'grupo', f'{animal(expected):02d}', group[0])

    # Mesmo lote curto usado na verificação do executável portátil.
    digits = ['0194', '732', '0001', '4186']
    crops = []
    for value in digits:
        image = np.full((83, 206, 3), 255, dtype=np.uint8)
        cv2.putText(image, value, (16, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.9, (0, 0, 0), 3, cv2.LINE_AA)
        crops.append(prepare_crop(image))
    for expected, (detected, _) in zip(digits, recognize_digits(executable, crops), strict=True):
        check('Lote curto', 'número', expected, detected)

    print(f"Tesseract · {correct.total()}/{counts.total()} células sintéticas"
          f" · {correct['prêmio']}/{counts['prêmio']} prêmios"
          f" · {correct['grupo']}/{counts['grupo']} grupos"
          f" · {correct['número']}/{counts['número']} números avulsos")
    if failures:
        raise AssertionError('\n'.join(failures))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--tesseract-bin')
    source.add_argument('--tesseract-dir', type=Path, help='Pasta da reserva portátil no Windows')
    args = parser.parse_args()
    bundle = args.tesseract_dir.resolve() if args.tesseract_dir else None
    with patch.object(ocr_retry, 'PORTABLE_TESSERACT', bundle) if bundle else nullcontext():
        executable = args.tesseract_bin or ocr_retry.find_tesseract()
        if bundle and executable != str(bundle / 'tesseract.exe'):
            parser.error('A pasta precisa conter tesseract.exe e tessdata/eng.traineddata.')
        if not executable:
            parser.error('Informe o caminho do Tesseract em --tesseract-bin.')
        replay(executable)
        synthetic(executable)
