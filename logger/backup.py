"""Copy the listening database here from the machine that runs the logger, and check it.

    python backup.py HOST FOLDER

Needs key-based SSH to HOST, with python on its path. Keeps the newest KEEP daily copies.
Old copies are removed only after the new one passes its checks.
"""
import contextlib
import datetime as dt
import pathlib
import sqlite3
import subprocess
import sys

KEEP = 14
# SQLite's own backup gives a complete copy even while the logger is writing.
REMOTE = """
import pathlib, sqlite3
folder = pathlib.Path.home() / "dnb-listening"
source = sqlite3.connect(f"{(folder / 'listening.db').as_uri()}?mode=ro", uri=True)
copy = sqlite3.connect(folder / "backup.db")
source.backup(copy)
copy.close()
"""


def count(path):
    """Return how many readings a copy holds, or raise if it is damaged."""
    with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError(f"{path.name} is damaged")
        return db.execute("SELECT COUNT(*) FROM samples").fetchone()[0]


def accept(new, folder, today):
    """File a fetched copy under today's date, unless it holds less than the last good one."""
    copies = sorted(folder.glob("listening-*.db"))
    rows = count(new)
    before = count(copies[-1]) if copies else 0
    if rows < before:
        raise ValueError(f"new copy has {rows} readings, but the last had {before}. Old copies kept")
    new.replace(folder / f"listening-{today}.db")
    for old in sorted(folder.glob("listening-*.db"))[:-KEEP]:
        old.unlink()
    return rows


def command(*args, **options):
    done = subprocess.run(args, capture_output=True, text=True, timeout=300,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **options)
    if done.returncode:
        raise RuntimeError(f"{args[0]} failed: {done.stderr.strip()[-200:]}")


def main(host, folder):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now()
    try:
        command("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", host, "python -", input=REMOTE)
        command("scp", "-q", "-o", "BatchMode=yes", f"{host}:dnb-listening/backup.db", str(folder / "incoming.db"))
        result = f"ok, {accept(folder / 'incoming.db', folder, now.date().isoformat())} readings"
    except Exception as error:
        result = f"FAILED: {error}"
    with open(folder / "backup.log", "a", encoding="utf8") as log:
        log.write(f"{now:%Y-%m-%d %H:%M} {result}\n")
    if sys.stdout:
        print(result)
    return 0 if result.startswith("ok") else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    raise SystemExit(main(*sys.argv[1:]))
