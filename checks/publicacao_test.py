"""Exercita a publicação por ID com GitHub e artefatos de ensaio locais."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/publicar-windows.sh"
REPO = "fixture/kyara"
RUN = "123456"
REVISION = "a" * 40
VERSION = "3.0.11"
TAG = f"v{VERSION}"
REPO_API = f"repos/{REPO}"
RUN_API = f"{REPO_API}/actions/runs/{RUN}"
RELEASES = f"{REPO_API}/releases"
RELEASE_ID = 731
RELEASE_API = f"{RELEASES}/{RELEASE_ID}"
COMMIT_API = f"{REPO_API}/commits/{TAG}"
UPLOAD = f"https://uploads.github.com/{RELEASE_API}/assets"
PUBLIC_URL = f"https://github.com/{REPO}/releases/tag/{TAG}"
DRAFT_URL = f"https://github.com/{REPO}/releases/tag/untagged-fixture"
EXE = "Kyara-Studio-3.exe"
MANIFEST = "SHA512.txt"
FILE_IDS = {EXE: 910, MANIFEST: 911}
EXE_BYTES = b"MZKyara Windows fixture\n"
EXE_DIGEST = hashlib.sha512(EXE_BYTES).hexdigest()
BAD_DIGEST = "sha256:" + "0" * 64
OCR_STEP = "Validar mídias, PaddleOCR nos seis canais e captura sem áudio"
CHROMIUM_STEP = "Conferir mesa e transmissão no Chromium"
UPDATE_STEP = "Atualizar a 3.0.10 no mesmo perfil e conferir a revisão em teste"
REPLAY_JOB = "Reprise de extração com Toxiproxy e OBS Portátil"
PROGRAM_STEP = "Verificar publicação única e imagem do Programa após a queda"


def manifest(digest=EXE_DIGEST):
    return f"{digest}  {EXE}\r\n".encode()


def artifact_data(name, digest=EXE_DIGEST):
    return EXE_BYTES if name == EXE else manifest(digest)


def asset(name, digest=None):
    checksum = digest or "sha256:" + hashlib.sha256(artifact_data(name)).hexdigest()
    return {"id": 100 + FILE_IDS[name], "name": name, "digest": checksum, "state": "uploaded"}


def release(*, draft=True, target=REVISION, assets=()):
    return {
        "id": RELEASE_ID, "tag_name": TAG, "target_commitish": target,
        "draft": draft, "prerelease": False, "assets": list(assets),
        "upload_url": UPLOAD + "{?name,label}",
        "html_url": DRAFT_URL if draft else PUBLIC_URL,
    }


class TagNotFound(Exception):
    pass


def completed_job(name, steps=()):
    return {
        "name": name,
        "conclusion": "success",
        "steps": [{"name": step, "conclusion": conclusion}
                  for step, conclusion in steps if conclusion is not None],
    }


def read_api(endpoint, state):
    current = state["release"]
    if endpoint == RUN_API:
        return {"path": ".github/workflows/homologacao.yml", "head_repository": {"full_name": REPO},
                "head_branch": "main", "head_sha": REVISION, "status": "completed",
                "conclusion": "success" if state["approved"] else "failure"}
    if endpoint == RUN_API + "/jobs":
        return {"jobs": [
            completed_job("windows", [(OCR_STEP, state["ocr_conclusion"]),
                                      (CHROMIUM_STEP, state["chromium_conclusion"])]),
            completed_job("Atualização direta no Windows", [(UPDATE_STEP, state["update_conclusion"])]),
            completed_job(REPLAY_JOB, [(PROGRAM_STEP, state["obs_conclusion"])]),
        ]}
    if endpoint == RUN_API + "/artifacts?per_page=100":
        return {"artifacts": [
            {"id": file_id, "name": name, "expired": False,
             "digest": "sha256:" + hashlib.sha256(artifact_data(name, state["artifact_digest"])).hexdigest()}
            for name, file_id in FILE_IDS.items()
        ]}
    for name, file_id in FILE_IDS.items():
        if endpoint == f"{REPO_API}/actions/artifacts/{file_id}/zip":
            data = artifact_data(name, state["artifact_digest"])
            return data + b"alterado" if state["bad_download"] == name else data
    if endpoint == f"{REPO_API}/compare/{REVISION}...main":
        return {"status": "ahead"}
    if endpoint == f"{REPO_API}/contents/studio.go?ref={REVISION}":
        return f'package main\nconst version = "{VERSION}"\n'
    if endpoint == RELEASES + "?per_page=100":
        older = {"id": 10, "tag_name": "v3.0.8", "draft": False, "prerelease": False}
        # Um rascunho recém-criado ainda pode estar ausente até da listagem autenticada.
        return [older, current] if current and not (state["created"] and current["draft"]) else [older]
    if endpoint == RELEASE_API and current:
        return current
    if endpoint == f"{REPO_API}/git/matching-refs/tags/{TAG}":
        return [{"ref": f"refs/tags/{TAG}"}] if state["tag_revision"] else []
    if endpoint == COMMIT_API:
        if not state["tag_revision"]:
            raise TagNotFound
        return {"sha": state["tag_revision"]}
    if endpoint.startswith(RELEASES + "/tags/"):
        raise TagNotFound
    if endpoint == "graphql":
        return {"data": {"repository": {"release": None}}}
    raise AssertionError(f"GET inesperado: {endpoint}")


def api_call(args, state):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("endpoint")
    parser.add_argument("--method", default="GET")
    parser.add_argument("--paginate", action="store_true")
    parser.add_argument("--jq")
    parser.add_argument("-H", action="append", default=[])
    parser.add_argument("-f", action="append", default=[])
    parser.add_argument("-F", action="append", default=[])
    parser.add_argument("--input", type=Path)
    call = parser.parse_args(args)
    endpoint = call.endpoint
    state["calls"].append([call.method, endpoint])
    if endpoint == "graphql":
        value = read_api(endpoint, state)
    elif call.method == "GET":
        value = read_api(endpoint, state)
    elif call.method == "POST" and endpoint == RELEASES:
        raw = dict(field.split("=", 1) for field in call.f)
        assert raw == {"tag_name": TAG, "target_commitish": REVISION, "name": f"Kyara Studio {VERSION}",
                       "body": f"Atualização para Windows. [Homologação do executável](https://github.com/{REPO}/actions/runs/{RUN})."}
        assert set(call.F) == {"draft=true", "prerelease=false"}
        assert state["release"] is None, "Criação duplicada"
        state["created"] = True
        value = state["release"] = release()
    elif call.method == "POST" and endpoint in {f"{UPLOAD}?name={name}" for name in FILE_IDS}:
        name = endpoint.split("?name=", 1)[1]
        current = state["release"]
        assert current["draft"] and all(a["name"] != name for a in current["assets"]), "Upload sobre um arquivo existente"
        assert call.H == ["Content-Type: application/octet-stream"] and call.input.name == name
        assert call.input.read_bytes() == artifact_data(name)
        value = asset(name, BAD_DIGEST if state["bad_upload_digest"] else None)
        current["assets"].append(value)
    elif call.method == "PATCH" and endpoint == RELEASE_API:
        assert call.F == ["draft=false"] and call.f == ["make_latest=true"]
        value = state["release"]
        assert value["draft"] and sorted(a["name"] for a in value["assets"]) == sorted(FILE_IDS)
        assert state["tag_revision"] in (None, value["target_commitish"]), "Sobrescrita de tag"
        state["tag_revision"] = value["target_commitish"]
        value.update(draft=False, html_url=PUBLIC_URL)
    else:
        raise AssertionError(f"Chamada inesperada: {args}")

    if isinstance(value, bytes):
        sys.stdout.buffer.write(value)
    elif call.jq:
        subprocess.run(["jq", "-cr", call.jq], input=json.dumps(value), text=True, check=True)
    else:
        print(value if isinstance(value, str) else json.dumps(value))


def fake_gh(args):
    state_file = Path(os.environ["PUBLICACAO_FIXTURE"])
    state = json.loads(state_file.read_text())
    try:
        if args[:1] == ["api"]:
            api_call(args[1:], state)
        else:
            raise AssertionError(f"Comando gh inesperado: {args}")
    except TagNotFound:
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
        return 1
    except (AssertionError, SystemExit) as error:
        state["unexpected"].append([args, str(error)])
        raise
    finally:
        state_file.write_text(json.dumps(state))
    return 0


class PublicacaoTest(unittest.TestCase):
    good_assets = [asset(name) for name in FILE_IDS]
    uploads = tuple(("POST", f"{UPLOAD}?name={name}") for name in FILE_IDS)

    def exercise(self, *, current=None, tag_revision=None, approved=True, artifact_digest=EXE_DIGEST,
                 bad_upload_digest=False, bad_download=None, ocr_conclusion="success",
                 obs_conclusion="success", chromium_conclusion="success", update_conclusion="success",
                 writes=(), success=True):
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            launcher = directory / "gh"
            launcher.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} "
                                f"{shlex.quote(str(Path(__file__).resolve()))} --fake-gh \"$@\"\n")
            launcher.chmod(0o700)
            state_file = directory / "state.json"
            state_file.write_text(json.dumps({
                "release": current, "tag_revision": tag_revision, "approved": approved,
                "artifact_digest": artifact_digest, "bad_download": bad_download, "bad_upload_digest": bad_upload_digest,
                "ocr_conclusion": ocr_conclusion, "obs_conclusion": obs_conclusion,
                "chromium_conclusion": chromium_conclusion, "update_conclusion": update_conclusion,
                "created": False, "calls": [], "unexpected": [],
            }))
            result = subprocess.run(["bash", str(SCRIPT)], cwd=directory, capture_output=True, text=True,
                                    env={"PATH": f"{directory}{os.pathsep}{os.defpath}", "GH_REPO": REPO,
                                         "GH_TOKEN": "fixture", "WINDOWS_RUN": RUN, "TMPDIR": scratch,
                                         "PUBLICACAO_FIXTURE": str(state_file), "LC_ALL": "C.UTF-8"}, timeout=15)
            state = json.loads(state_file.read_text())
        details = f"{result.stdout}\n{result.stderr}\n{state['calls']}"
        self.assertEqual(state["unexpected"], [], details)
        for _, endpoint in state["calls"]:
            self.assertFalse(endpoint.startswith(RELEASES + "/tags/"), details)
            self.assertNotEqual(endpoint, "graphql", details)
        self.assertEqual([tuple(call) for call in state["calls"] if call[0] in ("POST", "PATCH", "PUT", "DELETE")],
                         list(writes), details)
        self.assertEqual(result.returncode == 0, success, details)
        if success:
            self.assertEqual(result.stdout.splitlines()[-1], PUBLIC_URL, details)
        return state

    def test_first_publish_with_draft_hidden_from_tag_and_list(self):
        state = self.exercise(writes=(("POST", RELEASES), *self.uploads,
                                      ("PATCH", RELEASE_API)))
        calls = state["calls"]
        self.assertGreater(calls.index(["GET", COMMIT_API]), calls.index(["PATCH", RELEASE_API]))
        self.assertEqual(state["release"]["assets"], self.good_assets)

    def test_resumes_empty_draft_by_id(self):
        state = self.exercise(current=release(), writes=(*self.uploads, ("PATCH", RELEASE_API)))
        self.assertIn(["GET", RELEASE_API], state["calls"])

    def test_resumes_draft_between_uploads(self):
        state = self.exercise(current=release(assets=self.good_assets[:1]),
                              writes=(self.uploads[1], ("PATCH", RELEASE_API)))
        self.assertEqual(state["release"]["assets"], self.good_assets)

    def test_reuses_matching_asset_and_already_published_release(self):
        for draft in (True, False):
            with self.subTest(draft=draft):
                state = self.exercise(current=release(draft=draft, assets=self.good_assets),
                                      tag_revision=None if draft else REVISION,
                                      writes=(("PATCH", RELEASE_API),) if draft else ())
                self.assertIn(["GET", RELEASE_API], state["calls"])
                self.assertEqual(state["release"]["assets"], self.good_assets)

    def test_refuses_wrong_revision_or_existing_digest(self):
        for current in (release(target="b" * 40), release(assets=[asset(EXE, BAD_DIGEST)])):
            with self.subTest(current=current):
                state = self.exercise(current=current, success=False)
                self.assertEqual(state["release"], current)

    def test_requires_approval_and_valid_artifact_checksum(self):
        rejected = self.exercise(approved=False, success=False)
        self.assertEqual(rejected["calls"], [["GET", RUN_API]])
        self.exercise(artifact_digest="0" * 128, success=False)
        self.exercise(bad_download=EXE, success=False)

    def test_requires_ocr_program_and_update_step_evidence(self):
        for step in ("ocr_conclusion", "obs_conclusion", "chromium_conclusion", "update_conclusion"):
            for conclusion in (None, "failure", "skipped"):
                with self.subTest(step=step, conclusion=conclusion):
                    state = self.exercise(**{step: conclusion}, success=False)
                    self.assertEqual(state["calls"], [["GET", RUN_API], ["GET", RUN_API + "/jobs"]])

    def test_refuses_bad_digest_from_upload_before_publishing(self):
        state = self.exercise(bad_upload_digest=True, success=False,
                              writes=(("POST", RELEASES), self.uploads[0]))
        self.assertTrue(state["release"]["draft"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fake-gh"]:
        sys.exit(fake_gh(sys.argv[2:]))
    unittest.main()
