"""Ensaio isolado do Guardian com o mesmo PaddleOCR usado nas transmissões."""
import json
import sys


def run():
    motor, image, channel, slot_data = sys.argv[1:]
    sys.path.insert(0, motor)
    from voice_runtime import preparar_voz
    preparar_voz()
    import cv2
    import numpy as np
    from board import Board, Verify

    slot = json.loads(slot_data)
    frame = cv2.imdecode(np.fromfile(image, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("imagem sem quadro legível")
    rows, message = Board().read(frame, slot, None, channel, slot)
    accepted = {prize for prize, _, _ in Verify(slot['Name']).video(rows, 0)}
    result = {
        'message': message,
        'rows': [{'prize': prize, 'number': number, 'confidence': score,
                  'accepted': prize in accepted} for prize, (number, score) in sorted(rows.items())],
    }
    print('GUARDIAN ' + json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    run()
