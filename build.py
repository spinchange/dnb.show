"""Build the static site into dist/ from data/*.json.

Standard library only. Run: python build.py   (add --release for the published build)
"""
import argparse
import datetime as dt
import html
import json
import pathlib
import shutil

ROOT = pathlib.Path(__file__).parent
STYLES = {"liquid": "Liquid", "jungle": "Jungle", "neuro": "Neurofunk", "deep": "Deep", "talk": "Talk"}
# One bad day is usually the network. Only call a station down after this many failed checks in a row.
DOWN_AFTER = 3
NEW_DAYS = 7
NEW_LIMIT = 6
REPO_NOTE = "GitHub Pages"
e = html.escape


def nice_date(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def link(url, text, label):
    return f'<a href="{e(url)}" aria-label="{e(label)}">{e(text)}</a>'


def item(entry, side):
    styles = entry["styles"]
    meta = f'<p class="meta">{e(", ".join(STYLES[s] for s in styles))}</p>' if styles else ""
    return (f'<li id="{e(entry["id"])}" data-styles="{" ".join(styles)}"><div><h3><a href="{e(entry["url"])}">{e(entry["name"])}</a></h3>'
            f'<p>{e(entry["about"])}</p>{meta}</div><div class="side">{side}</div></li>')


def station(entry, status):
    if not status.get("ok"):
        state = '<b class="off">Not confirmed yet</b>'
    elif status["fails"] >= DOWN_AFTER:
        state = f'<b class="off">Not answering. Last heard {nice_date(status["ok"])}</b>'
    else:
        state = f'<b>On air, checked {nice_date(status["ok"])}</b>'
    return item(entry, state + link(entry["stream"], "Direct stream", f'{entry["name"]} direct stream'))


def show(entry, status):
    latest = status.get("latest")
    state = f'<b>Latest {nice_date(latest)}</b>' if latest else '<b class="off">Date not confirmed</b>'
    if status.get("title"):
        title = status["title"]
        state += f'<div class="meta">{e(title if len(title) <= 90 else title[:88].rstrip() + "…")}</div>'
    links = dict(entry.get("links", {}))
    if not entry["feed"].startswith("bbc:"):
        links["RSS"] = entry["feed"]
    return item(entry, state + "".join(link(u, n, f'{entry["name"]} on {n}') for n, u in links.items()))


def is_quiet(status, checked, days):
    latest = status.get("latest")
    return bool(latest) and (dt.date.fromisoformat(checked) - dt.date.fromisoformat(latest)).days > days


def days_between(earlier, later):
    return (dt.date.fromisoformat(later) - dt.date.fromisoformat(earlier)).days


def silence_before(latest, dates):
    """Days between the latest episode and the one before it, or None when there is no earlier one on record."""
    earlier = [d for d in dates if d < latest]
    return days_between(max(earlier), latest) if earlier else None


def build_new(shows, status, history, quiet_days):
    """Shows with an episode in the last week. Ones returning from a long silence come first."""
    rows = []
    for s in shows:
        entry = status["entries"].get(s["id"], {})
        latest = entry.get("latest")
        if not latest or days_between(latest, status["checked"]) >= NEW_DAYS:
            continue
        gap = silence_before(latest, history["episodes"].get(s["id"], []))
        rows.append((bool(gap and gap > quiet_days), latest, s, entry.get("title", ""), gap))
    if not rows:
        return ""
    rows.sort(key=lambda row: row[:2], reverse=True)
    cells = []
    for back, latest, s, title, gap in rows[:NEW_LIMIT]:
        title = title if len(title) <= 70 else title[:68].rstrip() + "…"
        note = f'<b class="back">Back after {gap} days</b>' if back else ""
        day = dt.date.fromisoformat(latest)
        cells.append(f'<li>{note}<a href="#{e(s["id"])}">{e(s["name"])}</a><span>{e(title)}</span><span>{day:%A} {day.day} {day:%B}</span></li>')
    more = f'<p class="more">And {len(rows) - NEW_LIMIT} more in the list below.</p>' if len(rows) > NEW_LIMIT else ""
    return f'<section id="new"><h2>New this week</h2><ul>{"".join(cells)}</ul>{more}</section>'


def page(site, title, description, body, script=""):
    token = site["cloudflare_analytics_token"]
    beacon = ""
    policy = "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'"
    if token:
        policy += "; script-src 'self' https://static.cloudflareinsights.com; connect-src https://cloudflareinsights.com"
        config = e(json.dumps({"token": token}))
        beacon = f'<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon="{config}"></script>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="style.css">
</head>
<body>
{body}
{script}{beacon}
</body>
</html>
"""


def disc():
    grooves = "".join(f'<circle cx="300" cy="300" r="{r}"/>' for r in range(128, 290, 9))
    return f"""<svg class="disc" viewBox="0 0 600 600" aria-hidden="true">
<defs><clipPath id="c"><circle cx="300" cy="300" r="298"/></clipPath></defs>
<circle cx="300" cy="300" r="298" fill="#15120f"/>
<g clip-path="url(#c)" fill="#2e2922"><path d="M300 300 40-20 190-60Z"/><path d="M300 300 560 620 410 660Z"/></g>
<g fill="none" stroke="#000" stroke-width="2">{grooves}</g>
<circle cx="300" cy="300" r="108" fill="#fff"/><path d="M192 300a108 108 0 0 0 216 0Z" fill="#d9301a"/>
<text x="300" y="276" text-anchor="middle" font-family="Archivo,sans-serif" font-weight="800" font-size="34" fill="#15120f">dnb.show</text>
<text x="300" y="352" text-anchor="middle" font-family="Archivo,sans-serif" font-weight="600" font-size="21" fill="#fff">174 bpm</text>
<circle cx="300" cy="300" r="9" fill="#ffc61a"/></svg>"""


def footer(site):
    mail = site["contact_email"]
    contact = f' Spotted a dead link or a missing show? <a href="mailto:{e(mail)}">{e(mail)}</a>.' if mail else ""
    return (f'<footer class="in"><p>{e(site["domain"])} is an independent list of links. It hosts no audio, takes no payment for listings '
            f'and is not affiliated with the stations, shows or labels named here.{contact}</p>'
            '<p><a href="index.html">Directory</a> &nbsp; <a href="privacy.html">Privacy and disclosures</a></p></footer>')


def build_index(site, stations, shows, status, history):
    entries, checked = status["entries"], status["checked"]
    get = lambda s: entries.get(s["id"], {"fails": 0})
    newest = sorted(shows, key=lambda s: get(s).get("latest", ""), reverse=True)
    quiet = [s for s in newest if is_quiet(get(s), checked, site["quiet_after_days"])]
    active = [s for s in newest if s not in quiet]
    used = {t for s in stations + shows for t in s["styles"]}
    buttons = '<button type="button" data-style="" aria-pressed="true">All</button>' + "".join(
        f'<button type="button" data-style="{k}" aria-pressed="false">{v}</button>' for k, v in STYLES.items() if k in used)
    buttons += '<button type="button" data-style="starred" aria-pressed="false">★ Starred</button>'
    mail = site["contact_email"]
    suggest = f'<a href="mailto:{e(mail)}?subject=Suggestion%20for%20dnb.show">Suggest a station or show</a>' if mail else ""
    quiet_html = "" if not quiet else (
        '<section id="quiet"><h2>Gone quiet</h2><p>Nothing new for '
        f'{site["quiet_after_days"]} days or more. Kept for the back catalogue, and moved back up if they return.</p>'
        f'<ul>{"".join(show(s, get(s)) for s in quiet)}</ul></section>')
    body = f"""<header class="top">{disc()}<div class="in">
<h1>Drum and bass radio and podcasts that are still going</h1>
<p>{len(stations)} stations and {len(active)} active shows, picked by hand. Streams and feeds last checked on {nice_date(checked)}.</p>
<div class="do"><button type="button" id="share" hidden>Share this list</button>{suggest}</div>
</div></header>
<main class="in">
<div class="tools" role="group" aria-label="Filter the list" hidden><input id="search" type="search" placeholder="Search" aria-label="Search the list">{buttons}</div>
<p id="none" role="status" hidden></p>
{build_new(shows, status, history, site["quiet_after_days"])}
<section id="stations"><h2>Radio stations</h2><p>Streaming around the clock. The name goes to the station; the direct stream opens in your browser or a player such as VLC.</p>
<ul>{"".join(station(s, get(s)) for s in stations)}</ul></section>
<section id="shows"><h2>Podcasts and shows</h2><p>Most recently updated first.</p>
<ul>{"".join(show(s, get(s)) for s in active)}</ul></section>
{quiet_html}
</main>
{footer(site)}"""
    return page(site, "dnb.show: drum and bass radio and podcasts",
                "A hand-picked directory of drum and bass radio stations and podcasts, checked to make sure they are still going.",
                body, '<script src="filter.js"></script>')


def build_privacy(site):
    """The analytics wording follows the same setting that adds the analytics script."""
    domain, mail = e(site["domain"]), e(site["contact_email"])
    if site["cloudflare_analytics_token"]:
        analytics = """<p>This site uses Cloudflare Web Analytics to count visits. A small script from Cloudflare runs on each page and reports things like the page viewed, the site that referred you, your country, browser and device type, and how fast the page loaded.</p>
<p>Cloudflare says the service does not use cookies or local storage to collect these figures, and does not fingerprint visitors. Like any web request, loading the script gives Cloudflare your IP address. We see only totals, not individuals. We use them to learn which parts of the list are useful.</p>
<p>If you block the script, the site works just the same. See <a href="https://www.cloudflare.com/web-analytics/">Cloudflare Web Analytics</a> and <a href="https://www.cloudflare.com/privacypolicy/">Cloudflare's privacy policy</a>.</p>"""
    else:
        analytics = "<p>This site does not currently use any analytics.</p>"
    contact = f'<h2>Contact</h2><p>Questions, corrections, or a listing you want changed or removed: <a href="mailto:{mail}">{mail}</a>. If you email us, we use your address only to reply.</p>' if mail else ""
    body = f"""<main class="in text">
<h1>Privacy and disclosures</h1>
<p>Last updated {nice_date(site["privacy_updated"])}.</p>
<h2>In short</h2>
<p>{domain} sets no cookies, shows no ads, has no accounts and does not sell or share personal information for advertising.</p>
<h2>Analytics</h2>
{analytics}
<h2>Stars and sharing</h2>
<p>When you star something, the list of stars is saved in your own browser, using local storage. It is never sent to us, and it does not follow you to other devices. Unstar everything or clear this site's data in your browser to remove it.</p>
<p>Share buttons open your device's own share menu or copy a link. There are no social media widgets here.</p>
<h2>Hosting</h2>
<p>The site is hosted on {REPO_NOTE}. GitHub logs visitors' IP addresses for security purposes. We do not have access to those logs. See <a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement">GitHub's privacy statement</a>.</p>
<h2>Links to other sites</h2>
<p>Every station and show is run by someone else. When you follow a link or open a stream, you connect to their servers, and their privacy practices apply, including any cookies, ads or tracking they use.</p>
<h2>Listings</h2>
<p>Listings are chosen by hand. Nobody pays to be included and there are no affiliate links. {domain} is independent and not affiliated with or endorsed by anyone listed. Names and trademarks belong to their owners.</p>
<p>No audio is hosted or rebroadcast here. Dates and on-air status come from an automatic check and can be wrong or out of date.</p>
{contact}
</main>
{footer(site)}"""
    return page(site, "Privacy and disclosures: dnb.show", "What dnb.show collects, who hosts it and how listings are chosen.", body)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true", help="fail if anything needed for publishing is missing")
    args = parser.parse_args()
    load = lambda name: json.loads((ROOT / "data" / f"{name}.json").read_text("utf8"))
    site, stations, shows, status, history = (load(n) for n in ("site", "stations", "shows", "status", "history"))
    if not site["contact_email"]:
        message = "contact_email is empty in data/site.json. The privacy page needs a way to reach you."
        if args.release:
            raise SystemExit(message)
        print("Note:", message)
    dist = ROOT / "dist"
    shutil.rmtree(dist, ignore_errors=True)
    shutil.copytree(ROOT / "assets", dist)
    write = lambda name, text: (dist / name).write_text(text, "utf8", newline="\n")
    write("index.html", build_index(site, stations, shows, status, history))
    write("privacy.html", build_privacy(site))
    write("CNAME", site["domain"] + "\n")
    print(f"Built {len(stations)} stations and {len(shows)} shows into {dist}")


if __name__ == "__main__":
    main()
