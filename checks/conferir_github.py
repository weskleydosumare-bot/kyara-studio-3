"""Confere a base e as PRs da Kyara sem modificar a árvore de trabalho."""

import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REPO = "weskleydosumare-bot/kyara-studio-3"
MAIN = "origin/main"


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, encoding="utf-8", timeout=60).rstrip("\n")


def paths(*args):
    return set(run("git", *args, "-z").split("\0")) - {""}


def version(text):
    match = re.search(r'^const version = "([^"]+)"', text, re.MULTILINE)
    if not match:
        raise ValueError("Não foi possível identificar a versão em studio.go.")
    return match[1]


def main():
    run("git", "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "origin",
        "refs/heads/main:refs/remotes/origin/main")
    head = run("git", "rev-parse", "HEAD")
    remote = run("git", "rev-parse", MAIN)
    base = run("git", "merge-base", head, remote)
    local = paths("diff", "--no-renames", "--name-only", base)
    local |= paths("ls-files", "--others", "--exclude-standard")
    behind = base != remote
    print("Local", head[:12], "·", version((ROOT / "studio.go").read_text(encoding="utf-8")))
    print(MAIN, remote[:12], "·", version(run("git", "show", remote + ":studio.go")))
    print(run("git", "log", "-4", "--oneline", remote))
    if behind:
        print("ATENÇÃO · A base local ainda não inclui todos os commits da main.")
        overlap = local & paths("diff", "--no-renames", "--name-only", base, remote)
        if overlap:
            print("Em comum com a atualização da main ·", ", ".join(sorted(overlap)))

    tag = run("gh", "release", "view", "--repo", REPO, "--json", "tagName", "--jq", ".tagName")
    print("Última versão publicada ·", tag)
    pulls = json.loads(run("gh", "pr", "list", "--repo", REPO, "--state", "open", "--limit", "100",
                           "--json", "number,title,isDraft,baseRefName,headRefOid,files,changedFiles"))
    print("PRs abertas ·", len(pulls))
    incomplete = len(pulls) == 100
    for pr in pulls:
        status = "rascunho" if pr["isDraft"] else "aberta"
        print(f'#{pr["number"]} → {pr["baseRefName"]} · {status} · {pr["headRefOid"][:12]} · {pr["title"]}')
        overlap = local & {f["path"] for f in pr["files"]}
        if overlap:
            print("  Arquivos em comum ·", ", ".join(sorted(overlap)))
        if len(pr["files"]) < pr["changedFiles"]:
            incomplete = True
    if incomplete:
        print("Consulta possivelmente parcial. Confira a lista completa no GitHub.")
    if run("git", "ls-remote", "--exit-code", "origin", "refs/heads/main").split()[0] != remote:
        print("A main mudou durante a consulta. Repita a verificação.")
        return 1
    return int(behind or incomplete)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        print("Consulta do GitHub incompleta.", error, file=sys.stderr)
        sys.exit(2)
