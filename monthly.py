"""Write the monthly review list as Markdown: what is down, quiet, broken or moved.

Reads data/status.json from the daily check, and opens every homepage and extra link itself.
Standard library only. Run: python monthly.py > review.md
"""
import concurrent.futures
import datetime as dt
import json
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import build
import check

# Sites that answer like this are usually refusing robots, and still work for people.
REFUSED = (401, 403, 405, 429)
RETRY_AFTER = 10
STALE_DAYS = 3


def site_of(url):
    return (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")


def same_site(a, b):
    """A subdomain of the same address still belongs to the same people."""
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def probe_once(url):
    """Return (kind, detail), where kind is ok, moved, refused or broken."""
    try:
        request = urllib.request.Request(url, headers=check.HEADERS)
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read(1)
            landed = site_of(response.geturl())
        return ("ok", "") if same_site(landed, site_of(url)) else ("moved", f"now goes to `{landed}`")
    except urllib.error.HTTPError as error:
        return ("refused" if error.code in REFUSED else "broken"), f"error {error.code}"
    except Exception as error:
        reason = getattr(error, "reason", error)
        if isinstance(reason, TimeoutError):
            return "broken", "did not answer"
        if isinstance(reason, socket.gaierror):
            return "broken", "address not found"
        return "broken", type(reason).__name__


def probe(url):
    """Try a broken page twice, since one failure is often just the network."""
    result = probe_once(url)
    if result[0] == "broken":
        time.sleep(RETRY_AFTER)
        result = probe_once(url)
    return result


def page_links(stations, shows):
    """Every (label, url) the directory sends people to, apart from streams and feeds."""
    links = []
    for entry in stations + shows:
        links.append((entry["name"], entry["url"]))
        links += [(f'{entry["name"]} on {name}', url) for name, url in entry.get("links", {}).items()]
    return links


def report(stations, shows, channels, status, results, quiet_days, today):
    """`results` is a list of (label, url, kind, detail)."""
    entries, checked = status["entries"], status["checked"]
    get = lambda entry: entries.get(entry["id"], {"fails": 0})
    last_ok = lambda entry: build.nice_date(get(entry)["ok"]) if get(entry).get("ok") else "never"
    failing = lambda entry: get(entry)["fails"] >= build.DOWN_AFTER
    named = lambda kind: [f"[{label}]({url}): {detail}" for label, url, k, detail in results if k == kind]
    sections = [
        ("Stations not answering", [f'[{s["name"]}]({s["url"]}): last heard {last_ok(s)}' for s in stations if failing(s)]),
        ("Show and channel feeds not working", [f'[{s["name"]}]({s["url"]}): last read {last_ok(s)}' for s in shows + channels if failing(s)]),
        ("Gone quiet", [f'[{s["name"]}]({s["url"]}): latest episode {build.nice_date(get(s)["latest"])}'
                        for s in shows + channels if not s.get("archive") and build.is_quiet(get(s), checked, quiet_days)]),
        ("Broken links", named("broken")),
        ("Links that now lead to another site", named("moved")),
        ("Could not be checked by a robot, so click these yourself", named("refused")),
    ]
    jobs = ["Answer suggestions sent to the contact address", "Skim the site and fix any description that is out of date"]
    if today.month % 3 == 1:
        jobs.append("Quarterly: search for new stations and shows, and drop any that have finished")
    lines = []
    if (today - dt.date.fromisoformat(checked)).days > STALE_DAYS:
        lines += [f"**The daily check last ran on {build.nice_date(checked)}.** Look at the Actions tab first, since the lists below may be out of date.", ""]
    found = [(title, rows) for title, rows in sections if rows]
    working = sum(kind == "ok" for _, _, kind, _ in results)
    lines.append(f"{working} of {len(results)} links opened normally. Streams and feeds last checked on {build.nice_date(checked)}.")
    for title, rows in found + [("Every time", jobs)]:
        lines += ["", f"## {title}", ""] + [f"- [ ] {row}" for row in rows]
    return "\n".join(lines) + "\n"


def main():
    load = lambda name: json.loads((check.DATA / f"{name}.json").read_text("utf8"))
    stations, shows, channels = load("stations"), load("shows"), load("channels")
    # YouTube's terms do not allow robots on its pages. A channel that disappears shows up as a failed check instead.
    links = [(label, url) for label, url in page_links(stations, shows) if same_site(site_of(url), "youtube.com") is False]
    urls = list(dict.fromkeys(url for _, url in links))
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        found = dict(zip(urls, pool.map(probe, urls)))
    if all(kind == "broken" for kind, _ in found.values()):
        raise SystemExit("Every link failed, so the network is probably down. No list written.")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(stations, shows, channels, load("status"), [(label, url, *found[url]) for label, url in links],
                 load("site")["quiet_after_days"], dt.datetime.now(dt.timezone.utc).date()), end="")


if __name__ == "__main__":
    main()
