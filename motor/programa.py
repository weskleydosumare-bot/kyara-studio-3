"""Evidência local da cena Programa. Não envia comandos de publicação."""
import base64
import hashlib
import json
import logging
from io import BytesIO
from pathlib import Path
import re
import threading
import time

from obs_updater import SCENES, program_name

LOG = logging.getLogger(__name__)
RESULTS = SCENES['resultados']
LIMIT = 30
STABLE_SECONDS = 8


def capture_image(client):
    """Só grava a cena da Kyara com sua fonte ativa, nunca o desktop ou uma cena externa."""
    from PIL import Image, ImageStat
    if program_name(client) != RESULTS:
        return
    items = client.get_scene_item_list(RESULTS).scene_items
    if not any(i['sourceName'] == 'Tela ' + RESULTS and i['sceneItemEnabled'] for i in items):
        return
    stream = client.get_stream_status().output_active
    recording = client.get_record_status().output_active
    at = time.time_ns() // 1_000_000
    reply = client.send('GetSourceScreenshot', {
        'sourceName': RESULTS, 'imageFormat': 'png', 'imageWidth': 1600, 'imageHeight': 900,
    })
    if program_name(client) != RESULTS:
        return
    image = base64.b64decode(reply.image_data.split(',', 1)[1], validate=True)
    with Image.open(BytesIO(image)) as shot:
        if shot.format != 'PNG' or shot.size != (1600, 900):
            return
        if ImageStat.Stat(shot.convert('L')).stddev[0] < 5:
            return
    return image, dict(At=at, Scene=RESULTS, Streaming=stream, Recording=recording)


def completed(info):
    """Usa as origens gravadas pela central, mesmo quando a live só confirmou o portal."""
    if (info.get('mode') != 'auto' or info.get('scene') != 'resultados'
            or info.get('stage') != 'Concluída' or not info.get('focus')
            or not info['prefs']['Running'] or not info['prefs']['Switch']):
        return []
    rounds = []
    slots = [s for s in (info['focus'], info.get('pair')) if s]
    for slot in sorted(slots, key=lambda s: s['Name'].startswith('LOOK ')):
        if slot['Day'] != info['day']:
            return []
        rows = sorted((r for r in info['results'] if r['Day'] == slot['Day']
                       and r['Name'] == slot['Name']), key=lambda r: r['Prize'])
        if [r['Prize'] for r in rows] != list(range(1, 8)):
            return []
        prizes = [{k: row[k] for k in ('Prize', 'Number', 'Origin', 'At')} for row in rows]
        rounds.append(dict(Name=slot['Name'], Time=slot['Time'], Day=slot['Day'], Prizes=prizes))
    return rounds


def write_atomic(path, data):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_bytes(data)
    tmp.replace(path)


def trim(folder):
    reports = sorted((p for p in folder.glob('*.json') if re.fullmatch('[a-f0-9]{64}', p.stem)),
                     key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for old in reports[LIMIT:]:
        old.unlink(missing_ok=True)
        old.with_suffix('.png').unlink(missing_ok=True)


class ProgramProof:
    """Mantém no máximo uma consulta de imagem em voo, em conexão separada."""
    def __init__(self, folder):
        self.folder = Path(folder)
        self.key = None
        self.done = None
        self.job = None
        self.retry_at = 0
        self.reads = {}
        self.lock = threading.Lock()
        self.notice = ''

    def read(self, slot, hits, reader, *, read_at=None):
        # Chamado somente pelo monitor ao vivo. Reprises de arquivo não entram.
        if read_at is None:
            read_at = time.time_ns() // 1_000_000
        with self.lock:
            for prize, number, _ in hits:
                key = (slot['Day'], slot['Name'], prize, number)
                self.reads.setdefault(key, (reader, read_at))
            if len(self.reads) > 512:
                self.reads = dict(list(self.reads.items())[-256:])

    def observe(self, info, active, password):
        rounds = completed(info) if active else []
        # Uma confirmação ao vivo pode chegar depois de o portal preencher a
        # última posição. Incluir as leituras na chave gera uma nova foto após
        # estabilizar, sem alterar a publicação ou o horário da imagem anterior.
        if rounds:
            with self.lock:
                for slot in rounds:
                    for row in slot['Prizes']:
                        read = self.reads.get((slot['Day'], slot['Name'], row['Prize'], row['Number']))
                        if read:
                            row.update(Reader=read[0], ReadAt=read[1])
        key = (info['prefs']['Port'], rounds) if rounds else None
        now = time.monotonic()
        if key != self.key:
            self.key = key
            self.retry_at = now + STABLE_SECONDS
            self.notice = ''
        if (not key or key == self.done or now < self.retry_at
                or self.job and self.job.is_alive()):
            return
        self.retry_at = now + 15
        self.job = threading.Thread(target=self._save, args=(key, password), daemon=True)
        self.job.start()

    def _save(self, key, password):
        from obsws_python import ReqClient
        port, rounds = key
        try:
            client = ReqClient(host='127.0.0.1', port=port, password=password, timeout=5)
            try:
                capture = capture_image(client)
            finally:
                client.disconnect()
            if self.key != key:
                return
            if not capture:
                self.notice = 'Aguardando imagem válida do Programa'
                return
            image, meta = capture
            if any(p.get('ReadAt', 0) > meta['At'] for slot in rounds for p in slot['Prizes']):
                self.notice = 'Aguardando sincronização do relógio'
                return
            digest = hashlib.sha256(image).hexdigest()
            meta.update(Port=port, SHA256=digest, Rounds=rounds)
            self.folder.mkdir(parents=True, exist_ok=True)
            write_atomic(self.folder / (digest + '.png'), image)
            write_atomic(self.folder / (digest + '.json'), json.dumps(meta, ensure_ascii=False).encode())
            self.done = key
            self.notice = 'Imagem salva no Guardian'
            trim(self.folder)
        except Exception as e:
            LOG.warning('Captura do Programa: %s', type(e).__name__)
            if self.key == key and self.done != key:
                self.notice = 'Captura pendente · nova tentativa automática'
