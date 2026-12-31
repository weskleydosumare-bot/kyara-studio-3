"""Exercita a publicação por ID com GitHub e artefatos de ensaio locais."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/publicar-windows.sh"
REPO = "fixture/kyara"
RUN = "123456"
REVISION = "a" * 40
VERSION = "3.0.9"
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
PACKAGE = "Kyara-Studio-3-Windows.zip"
EXE_BYTES = b"MZKyara Windows fixture\n"
EXE_DIGEST = hashlib.sha512(EXE_BYTES).hexdigest()
BAD_DIGEST = "sha256:" + "0" * 64


def manifest(digest=EXE_DIGEST):
    return f"{digest}  {EXE}\r\n".encode()


def write_artifact(directory, digest=EXE_DIGEST):
    (directory / EXE).write_bytes(EXE_BYTES)
    (directory / MANIFEST).write_bytes(manifest(digest))


def asset(digest):
    return {"id": 912, "name": PACKAGE, "digest": digest, "state": "uploaded"}


def release(*, draft=True, target=REVISION, assets=()):
    return {
        "id": RELEASE_ID, "tag_name": TAG, "target_commitish": target,
        "draft": draft, "prerelease": False, "assets": list(assets),
        "upload_url": UPLOAD + "{?name,label}",
        "html_url": DRAFT_URL if draft else PUBLIC_URL,
    }


class TagNotFound(Exception):
    pass


def read_api(endpoint, state):
    current = state["release"]
    if endpoint == RUN_API:
        return {"path": ".github/workflows/homologacao.yml", "head_repository": {"full_name": REPO},
                "head_branch": "main", "head_sha": REVISION, "status": "completed",
                "conclusion": "success" if state["approved"] else "failure"}
    if endpoint == RUN_API + "/jobs":
        return {"jobs": [{"name": name, "conclusion": "success"} for name in
                         ("windows", "Reprise de extração com Toxiproxy e OBS Portátil")]}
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
    elif call.method == "POST" and endpoint == f"{UPLOAD}?name={PACKAGE}":
        current = state["release"]
        assert current["draft"] and not current["assets"], "Upload sobre um pacote existente"
        assert call.H == ["Content-Type: application/zip"] and call.input.name == PACKAGE
        package_bytes = call.input.read_bytes()
        with ZipFile(io.BytesIO(package_bytes)) as zipped:
            assert sorted(zipped.namelist()) == sorted([EXE, MANIFEST])
            assert zipped.read(EXE) == EXE_BYTES and zipped.read(MANIFEST) == manifest()
        digest = BAD_DIGEST if state["bad_upload_digest"] else "sha256:" + hashlib.sha256(package_bytes).hexdigest()
        value = asset(digest)
        current["assets"].append(value)
    elif call.method == "PATCH" and endpoint == RELEASE_API:
        assert call.F == ["draft=false"] and call.f == ["make_latest=true"]
        value = state["release"]
        assert value["draft"] and len(value["assets"]) == 1
        assert state["tag_revision"] in (None, value["target_commitish"]), "Sobrescrita de tag"
        state["tag_revision"] = value["target_commitish"]
        value.update(draft=False, html_url=PUBLIC_URL)
    else:
        raise AssertionError(f"Chamada inesperada: {args}")

    if call.jq:
        subprocess.run(["jq", "-cr", call.jq], input=json.dumps(value), text=True, check=True)
    else:
        print(value if isinstance(value, str) else json.dumps(value))


def fake_gh(args):
    state_file = Path(os.environ["PUBLICACAO_FIXTURE"])
    state = json.loads(state_file.read_text())
    try:
        if args == ["run", "download", RUN, "--name", f"kyara-windows-{REVISION}"]:
            state["calls"].append(["DOWNLOAD", RUN])
            write_artifact(Path.cwd(), state["artifact_digest"])
        elif args[:1] == ["api"]:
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
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            write_artifact(directory)
            for name in (EXE, MANIFEST):
                os.utime(directory / name, (315532800, 315532800))  # 1980-01-01 UTC
            subprocess.run(["zip", "-X", "-q", PACKAGE, EXE, MANIFEST], check=True,
                           cwd=directory, env={"PATH": os.defpath, "TZ": "UTC"})
            digest = hashlib.sha256((directory / PACKAGE).read_bytes()).hexdigest()
            cls.good_asset = asset("sha256:" + digest)

    def exercise(self, *, current=None, tag_revision=None, approved=True, artifact_digest=EXE_DIGEST,
                 bad_upload_digest=False, writes=(), success=True):
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            launcher = directory / "gh"
            launcher.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} "
                                f"{shlex.quote(str(Path(__file__).resolve()))} --fake-gh \"$@\"\n")
            launcher.chmod(0o700)
            state_file = directory / "state.json"
            state_file.write_text(json.dumps({
                "release": current, "tag_revision": tag_revision, "approved": approved,
                "artifact_digest": artifact_digest, "bad_upload_digest": bad_upload_digest,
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
        state = self.exercise(writes=(("POST", RELEASES), ("POST", f"{UPLOAD}?name={PACKAGE}"),
                                      ("PATCH", RELEASE_API)))
        calls = state["calls"]
        self.assertGreater(calls.index(["GET", COMMIT_API]), calls.index(["PATCH", RELEASE_API]))
        self.assertEqual(state["release"]["assets"], [self.good_asset])

    def test_resumes_empty_draft_by_id(self):
        state = self.exercise(current=release(), writes=(("POST", f"{UPLOAD}?name={PACKAGE}"),
                                                         ("PATCH", RELEASE_API)))
        self.assertIn(["GET", RELEASE_API], state["calls"])

    def test_reuses_matching_asset_and_already_published_release(self):
        for draft in (True, False):
            with self.subTest(draft=draft):
                state = self.exercise(current=release(draft=draft, assets=[self.good_asset]),
                                      tag_revision=None if draft else REVISION,
                                      writes=(("PATCH", RELEASE_API),) if draft else ())
                self.assertIn(["GET", RELEASE_API], state["calls"])
                self.assertEqual(state["release"]["assets"], [self.good_asset])

    def test_refuses_wrong_revision_or_existing_digest(self):
        for current in (release(target="b" * 40), release(assets=[asset(BAD_DIGEST)])):
            with self.subTest(current=current):
                state = self.exercise(current=current, success=False)
                self.assertEqual(state["release"], current)

    def test_requires_approval_and_valid_artifact_checksum(self):
        rejected = self.exercise(approved=False, success=False)
        self.assertEqual(rejected["calls"], [["GET", RUN_API]])
        self.exercise(artifact_digest="0" * 128, success=False)

    def test_refuses_bad_digest_from_upload_before_publishing(self):
        state = self.exercise(bad_upload_digest=True, success=False,
                              writes=(("POST", RELEASES), ("POST", f"{UPLOAD}?name={PACKAGE}")))
        self.assertTrue(state["release"]["draft"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fake-gh"]:
        sys.exit(fake_gh(sys.argv[2:]))
    unittest.main()
