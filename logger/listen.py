"""Log how many people are listening to each station, and what is playing.

One run takes one reading of every source in sources.json and adds it to a SQLite file. A scheduler
runs it every few minutes. It reads only figures the stations publish, and only totals, never listeners.
Standard library only.

    python listen.py run DATABASE
    python listen.py report DATABASE [DAYS]
"""
import concurrent.futures
import datetime as dt
import json
import pathlib
import re
import sqlite3
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).parent
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; dnb.show listener survey; +https://dnb.show; hello@dnb.show)"}
# Shorter than this is a jingle, longer is a mix or a show.
TUNE_SECONDS = (90, 720)
SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (at INTEGER, station TEXT, listeners INTEGER, title TEXT, live INTEGER, error TEXT,
  PRIMARY KEY (station, at)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS samples_at ON samples (at);
-- seconds is NULL when the station does not say how long an item lasts.
CREATE TABLE IF NOT EXISTS plays (station TEXT, started INTEGER, artist TEXT, title TEXT, seconds INTEGER, live INTEGER,
  PRIMARY KEY (station, started)) WITHOUT ROWID;
"""


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=20) as response:
        return response.read(2_000_000).decode("utf8", "replace")


def clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def read_azuracast(body):
    data = json.loads(body)
    live = bool(data["live"]["is_live"])
    plays = []
    for item in [data.get("now_playing")] + data.get("song_history", []):
        if item and item.get("played_at") and item.get("song"):
            song = item["song"]
            plays.append((int(item["played_at"]), clean(song.get("artist")), clean(song.get("title")),
                          round(item.get("duration") or 0) or None, int(bool(item.get("streamer")))))
    now = data.get("now_playing") or {}
    return int(data["listeners"]["total"]), clean((now.get("song") or {}).get("text")), live, plays


def read_icecast(body):
    """Add up every quality the station offers, since each listener uses only one."""
    sources = json.loads(body)["icestats"].get("source", [])
    sources = [s for s in (sources if isinstance(sources, list) else [sources]) if "listeners" in s]
    if not sources:
        raise ValueError("no stream is connected")
    title = next((clean(s["title"]) for s in sources if s.get("title")), "")
    return sum(int(s["listeners"]) for s in sources), title, None, None


def read_shoutcast(body):
    data = json.loads(body)
    return int(data["currentlisteners"]), clean(data.get("songtitle")), None, None


def read_shoutcast1(body):
    """Old servers answer listeners,up,peak,limit,unique,bitrate,title."""
    fields = re.search(r"<body>(.*?)</body>", body, re.I | re.S)[1].split(",", 6)
    if fields[1] != "1":
        raise ValueError("stream is down")
    return int(fields[0]), clean(fields[6]), None, None


READERS = {"azuracast": read_azuracast, "icecast": read_icecast, "shoutcast": read_shoutcast, "shoutcast1": read_shoutcast1}


def read(source):
    try:
        return READERS[source["kind"]](fetch(source["url"])), None
    except Exception as error:
        return None, f"{type(error).__name__}: {error}"[:120]


def store(db, at, station, reading, error):
    """A failed reading is kept with no listener count, so it can never be mistaken for an empty room."""
    if reading is None:
        db.execute("INSERT OR IGNORE INTO samples VALUES (?,?,NULL,NULL,NULL,?)", (at, station, error))
        return
    listeners, title, live, plays = reading
    last = db.execute("SELECT title FROM samples WHERE station=? AND error IS NULL ORDER BY at DESC LIMIT 1", (station,)).fetchone()
    db.execute("INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?,NULL)", (at, station, listeners, title, live))
    if plays is None:
        # No history from this server, so a change of title is the start of something new.
        artist, dash, name = title.partition(" - ")
        plays = [(at, artist if dash else "", name if dash else title, None, None)] if title and (not last or last[0] != title) else []
    # An item still playing may not have its final length yet, so a later reading may correct it.
    db.executemany("INSERT INTO plays VALUES (?,?,?,?,?,?) ON CONFLICT DO UPDATE SET artist=excluded.artist, title=excluded.title, "
                   "seconds=excluded.seconds, live=excluded.live", [(station, *play) for play in plays])


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.executescript(SCHEMA)
    return db


def run(path):
    sources = json.loads((HERE / "sources.json").read_text("utf8"))
    at = int(time.time())
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        readings = list(pool.map(read, sources))
    db = connect(path)
    with db:
        for source, (reading, error) in zip(sources, readings):
            store(db, at, source["id"], reading, error)
    db.close()
    bad = [f"{s['id']} ({error})" for s, (_, error) in zip(sources, readings) if error]
    print(f"{dt.datetime.now():%Y-%m-%d %H:%M} read {len(sources) - len(bad)} of {len(sources)}{'. Failed: ' + ', '.join(bad) if bad else ''}")


def report(path, days=7):
    db = connect(path)
    since = int(time.time()) - days * 86400
    count, first, last = db.execute("SELECT COUNT(DISTINCT at), MIN(at), MAX(at) FROM samples WHERE at>=?", (since,)).fetchone()
    if not count:
        raise SystemExit("Nothing logged in that period.")
    when = lambda t: f"{dt.datetime.fromtimestamp(t):%d %b %H:%M}"
    print(f"{count} readings, {when(first)} to {when(last)}\n\n{'station':<24}{'average':>8}{'peak':>6}{'missed':>8}")
    for name, average, peak, missed in db.execute("SELECT station, AVG(listeners), MAX(listeners), AVG(error IS NOT NULL) FROM samples "
                                                  "WHERE at>=? GROUP BY station ORDER BY 2 DESC", (since,)):
        print(f"{name:<24}{'-' if average is None else f'{average:.1f}':>8}{'-' if peak is None else peak:>6}{missed:>8.0%}")
    tunes = [s["id"] for s in json.loads((HERE / "sources.json").read_text("utf8")) if s.get("tunes")]
    marks = ",".join("?" * len(tunes))
    print("\nplays  stations  tune")
    for plays, stations, artist, title in db.execute(
            f"SELECT COUNT(*), COUNT(DISTINCT station), artist, title FROM plays WHERE started>=? AND station IN ({marks}) AND artist<>'' "
            "AND (seconds IS NULL OR seconds BETWEEN ? AND ?) GROUP BY LOWER(artist), LOWER(title) ORDER BY 1 DESC, 2 DESC, 3 LIMIT 20",
            (since, *tunes, *TUNE_SECONDS)):
        print(f"{plays:>5}{stations:>10}  {artist} - {title}")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("run", "report"):
        raise SystemExit(__doc__)
    run(sys.argv[2]) if sys.argv[1] == "run" else report(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 7)
