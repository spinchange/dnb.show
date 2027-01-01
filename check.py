"""Check every station stream and show feed, and record the result in data/status.json.

Standard library only. Run: python check.py
"""
import concurrent.futures
import datetime as dt
import email.utils
import http.client
import json
import pathlib
import re
import urllib.request
import xml.etree.ElementTree as ET

DATA = pathlib.Path(__file__).parent / "data"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; dnb.show link checker)"}
MAX_FEED_BYTES = 20_000_000


def fetch(url, limit):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.headers.get_content_type(), response.read(limit)


def is_audio(content_type, body):
    return bool(body) and (content_type.startswith("audio/") or content_type in ("application/ogg", "application/octet-stream"))


def check_stream(url):
    """Return None when audio is flowing, otherwise a short reason."""
    try:
        content_type, body = fetch(url, 4096)
        return None if is_audio(content_type, body) else f"not audio ({content_type})"
    except http.client.BadStatusLine as error:
        # Old SHOUTcast servers answer "ICY 200 OK" instead of HTTP. That is a working stream.
        return None if "ICY 200" in str(error) else "bad response"
    except Exception as error:
        return f"{type(error).__name__}: {error}"[:120]


def parse_date(text):
    try:
        parsed = email.utils.parsedate_to_datetime(text.strip())
    except (ValueError, AttributeError, TypeError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)


def latest_episode(xml, match=None, now=None):
    """Return (date, title) of the newest published item whose title fits `match`."""
    now = now or dt.datetime.now(dt.timezone.utc)
    episodes = []
    for item in ET.fromstring(xml).iter("item"):
        title = re.sub(r"\s+", " ", item.findtext("title") or "").strip()
        date = parse_date(item.findtext("pubDate"))
        if date and date <= now + dt.timedelta(days=1) and (not match or re.search(match, title, re.I)):
            episodes.append((date, title))
    if not episodes:
        raise ValueError("no matching episodes")
    date, title = max(episodes)
    return date.date().isoformat(), title


def latest_bbc(page, today):
    dates = [d for d in re.findall(r'"release":\{"date":"(\d{4}-\d\d-\d\d)', page) if d <= today]
    if not dates:
        raise ValueError("no episode dates on page")
    return max(dates), ""


def check_show(show, today):
    try:
        if show["feed"].startswith("bbc:"):
            _, body = fetch(show["feed"][4:], MAX_FEED_BYTES)
            date, title = latest_bbc(body.decode("utf8", "replace"), today)
        else:
            _, body = fetch(show["feed"], MAX_FEED_BYTES)
            date, title = latest_episode(body, show.get("match"))
        return {"latest": date, "title": title}, None
    except Exception as error:
        return {}, f"{type(error).__name__}: {error}"[:120]


def record(previous, found, error, today):
    """Merge one check into the stored entry. A failure never erases what we knew."""
    if error is None:
        return {**found, "ok": today, "fails": 0}
    return {**previous, "fails": previous.get("fails", 0) + 1, "error": error}


def main():
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date().isoformat()
    stations = json.loads((DATA / "stations.json").read_text("utf8"))
    shows = json.loads((DATA / "shows.json").read_text("utf8"))
    path = DATA / "status.json"
    old = json.loads(path.read_text("utf8")) if path.exists() else {"entries": {}}
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        streams = [(s["id"], pool.submit(lambda s=s: ({}, check_stream(s["stream"])))) for s in stations]
        feeds = [(s["id"], pool.submit(check_show, s, today)) for s in shows]
        entries = {}
        for key, job in streams + feeds:
            found, error = job.result()
            entries[key] = record(old["entries"].get(key, {}), found, error, today)
            print(f"{'FAIL' if error else 'ok  '} {key} {error or found.get('latest', '')}")
    if all(entry["fails"] for entry in entries.values()):
        raise SystemExit("Everything failed, so the network is probably down. Status left unchanged.")
    path.write_text(json.dumps({"checked": today, "entries": entries}, indent=1, ensure_ascii=False) + "\n", "utf8", newline="\n")


if __name__ == "__main__":
    main()
