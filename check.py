"""Check every station stream and show feed.

The latest result goes in data/status.json, and data/history.json keeps the running record.

Standard library only. Run: python check.py
"""
import concurrent.futures
import datetime as dt
import email.utils
import http.client
import json
import pathlib
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

DATA = pathlib.Path(__file__).parent / "data"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; dnb.show link checker; +https://dnb.show; hello@dnb.show)"}
MAX_FEED_BYTES = 20_000_000
# How far back to read episode dates from a feed. Dates already in the history are never dropped.
BACKFILL_DAYS = 730


def fetch(url, limit):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.headers.get_content_type(), response.read(limit)


def opens(url):
    """False for pages that are gone or never answer. Sites that refuse bots still work for people."""
    try:
        fetch(url, 1)
        return True
    except urllib.error.HTTPError as error:
        return error.code in (401, 403, 405, 429)
    except Exception:
        return False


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


def episode_link(item, homepages):
    """The item's own web page, or "" when the feed gives none or only repeats the show's homepage."""
    link = (item.findtext("link") or "").strip()
    if not re.match(r"https?://[^\s/]+/", link) or link.rstrip("/") in homepages:
        return ""
    return link


def find_episodes(xml, match=None, now=None):
    """Return (date, title, link) for each published item whose title fits `match`, newest first."""
    now = now or dt.datetime.now(dt.timezone.utc)
    episodes = []
    root = ET.fromstring(xml)
    homepages = {(link.text or "").strip().rstrip("/") for link in root.findall("channel/link")}
    for item in root.iter("item"):
        title = re.sub(r"\s+", " ", item.findtext("title") or "").strip()
        date = parse_date(item.findtext("pubDate"))
        if date and date <= now + dt.timedelta(days=1) and (not match or re.search(match, title, re.I)):
            episodes.append((date.date().isoformat(), title, date, episode_link(item, homepages)))
    if not episodes:
        raise ValueError("no matching episodes")
    episodes.sort(key=lambda episode: episode[2], reverse=True)
    return [(day, title, link) for day, title, _, link in episodes]


def find_videos(xml):
    """Return the newest video in a YouTube channel feed, passing over Shorts when there is anything else."""
    atom = "{http://www.w3.org/2005/Atom}"
    videos = []
    for entry in ET.fromstring(xml).iter(atom + "entry"):
        link = entry.find(atom + "link").get("href")
        title = re.sub(r"\s+", " ", entry.findtext(atom + "title") or "").strip()
        videos.append(("/shorts/" not in link, entry.findtext(atom + "published")[:10], title, link))
    if not videos:
        raise ValueError("no videos in feed")
    _, date, title, link = max(videos)
    return {"latest": date, "title": title, "link": link}


def find_bbc(page, today):
    dates = [d for d in re.findall(r'"release":\{"date":"(\d{4}-\d\d-\d\d)', page) if d <= today]
    if not dates:
        raise ValueError("no episode dates on page")
    return [(date, "", "") for date in sorted(set(dates), reverse=True)]


def check_show(show, today):
    try:
        if show["feed"].startswith("bbc:"):
            _, body = fetch(show["feed"][4:], MAX_FEED_BYTES)
            episodes = find_bbc(body.decode("utf8", "replace"), today)
        else:
            _, body = fetch(show["feed"], MAX_FEED_BYTES)
            episodes = find_episodes(body, show.get("match"))
        date, title, link = episodes[0]
        link = link if link and opens(link) else ""
        return {"latest": date, "title": title, "link": link}, None, [episode[0] for episode in episodes]
    except Exception as error:
        return {}, f"{type(error).__name__}: {error}"[:120], []


def check_channel(channel):
    try:
        return find_videos(fetch(channel["feed"], MAX_FEED_BYTES)[1]), None, []
    except Exception as error:
        return {}, f"{type(error).__name__}: {error}"[:120], []


def record(previous, found, error, today):
    """Merge one check into the stored entry. A failure never erases what we knew."""
    if error is None:
        return {**found, "ok": today, "fails": 0}
    return {**previous, "fails": previous.get("fails", 0) + 1, "error": error}


def add_to_history(history, today, stations, episodes):
    """Count today's station checks as [passed, total], and add any episode dates not seen before."""
    day = history["stations"].setdefault(today, {})
    for key, up in stations.items():
        passed, total = day.get(key, [0, 0])
        day[key] = [passed + up, total + 1]
    oldest = (dt.date.fromisoformat(today) - dt.timedelta(days=BACKFILL_DAYS)).isoformat()
    for key, dates in episodes.items():
        known = set(history["episodes"].get(key, []))
        history["episodes"][key] = sorted(known | {date for date in dates if date >= oldest})
        if dates:
            # Some feeds list only recent episodes. Before this date a gap means "unknown", not "silent".
            reach = max(min(dates), oldest)
            history["since"][key] = min(history["since"].get(key, reach), reach)
    return history


def dump_history(history):
    """One line per day and per show, so each daily commit stays small and readable."""
    parts = []
    for name in ("stations", "episodes", "since"):
        rows = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(history[name].items()))
        parts.append(f' "{name}": {{\n{rows}\n }}')
    return "{\n" + ",\n".join(parts) + "\n}\n"


def main():
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date().isoformat()
    stations = json.loads((DATA / "stations.json").read_text("utf8"))
    shows = json.loads((DATA / "shows.json").read_text("utf8"))
    channels = json.loads((DATA / "channels.json").read_text("utf8"))
    path = DATA / "status.json"
    old = json.loads(path.read_text("utf8")) if path.exists() else {"entries": {}}
    history_path = DATA / "history.json"
    history = json.loads(history_path.read_text("utf8")) if history_path.exists() else {"stations": {}, "episodes": {}}
    history.setdefault("since", {})
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        streams = [(s["id"], pool.submit(lambda s=s: ({}, check_stream(s["stream"]), []))) for s in stations]
        feeds = [(s["id"], pool.submit(check_show, s, today)) for s in shows]
        videos = [(s["id"], pool.submit(check_channel, s)) for s in channels]
        entries, dates, up = {}, {}, {}
        station_ids, show_ids = ({s["id"] for s in group} for group in (stations, shows))
        for key, job in streams + feeds + videos:
            found, error, days = job.result()
            if key in station_ids:
                up[key] = error is None
            elif key in show_ids:
                dates[key] = days
            entries[key] = record(old["entries"].get(key, {}), found, error, today)
            print(f"{'FAIL' if error else 'ok  '} {key} {error or found.get('latest', '')}")
    if all(entry["fails"] for entry in entries.values()):
        raise SystemExit("Everything failed, so the network is probably down. Status left unchanged.")
    history_path.write_text(dump_history(add_to_history(history, today, up, dates)), "utf8", newline="\n")
    path.write_text(json.dumps({"checked": today, "entries": entries}, indent=1, ensure_ascii=False) + "\n", "utf8", newline="\n")


if __name__ == "__main__":
    main()
