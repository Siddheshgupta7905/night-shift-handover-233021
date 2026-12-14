"""Audit tracked and historical paths before a public push. Does not modify Git."""
from pathlib import PurePosixPath, Path
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", *args], cwd=Path(__file__).resolve().parent)


def forbidden(name):
    p = PurePosixPath(name.lower())
    return (p.suffix in {".csv", ".zip", ".pyc", ".db"} or ".sqlite" in p.name or
            p.name.startswith(".env") or
            bool(set(p.parts) & {"data", "work", "output", "changed", "__pycache__", ".venv"}))


def main():
    files = set()
    for raw in (git("ls-files","-z"), git("log","--all","--format=","--name-only","-z")):
        files.update(x.decode("utf-8",errors="replace").lstrip("\n") for x in raw.split(b"\0") if x)
    bad = sorted(name for name in files if name and forbidden(name))
    if bad:
        print("STOP. These files occur in the index or reachable history:")
        print(*bad, sep="\n")
        return 1
    print("PASS. No CSV, ZIP, working data or generated reports in the index or reachable history.")
    if "--final" in sys.argv:
        head = git("rev-parse","HEAD").strip()
        if git("status","--porcelain").strip():
            print("Local changes remain. Inspect git status.")
            return 1
        remote = git("ls-remote","origin","refs/heads/main").split()
        if not remote or remote[0] != head:
            print("The remote main branch does not match this commit.")
            return 1
        line = git("show","HEAD:README.md").decode("utf-8-sig").splitlines()[0]
        if not line.strip() or line.startswith("# Night shift handover"):
            print("The receipt still needs to be added.")
            return 1
        print("Remote main matches HEAD. Compare this first line with your portal receipt:")
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
