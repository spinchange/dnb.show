"""Build the static site into dist/ from data/*.json.

Standard library only. Run: python build.py   (add --release for the published build)
"""
import argparse
import datetime as dt
import hashlib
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
WEEKS = 52
# A show needs this many days on record before its regularity means anything.
MIN_RECORD_DAYS = 90
GAP_GROUPS = [(21, "Never quiet for more than three weeks"), (45, "Back within about six weeks"),
              (120, "Breaks of up to four months"), (None, "Longer breaks")]
REPO_NOTE = "GitHub Pages"
# For each kind of listing: how its own page describes it, the main link, the heading over its links, and a short name.
KINDS = {"stations": ("Drum and bass radio", "Open the station", "Listen", "Radio"), "shows": ("Drum and bass show", "Open the show", "Listen", "Show"),
         "channels": ("Drum and bass on YouTube", "Open on YouTube", "Watch", "YouTube")}
MORE_LIMIT = 6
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
            f'<p>{e(entry["about"])}</p>{meta}</div><div class="side">{side}{link(entry["id"], "Details", "Details about " + entry["name"])}</div></li>')


def episode(status, limit):
    """The latest episode's title, linked to its own page when the feed gave one."""
    title = status.get("title", "")
    text = e(title if len(title) <= limit else title[:limit - 2].rstrip() + "…")
    url = status.get("link", "")
    return f'<a href="{e(url)}">{text}</a>' if text and url.startswith(("https://", "http://")) else text


def station_side(entry, status):
    if not status.get("ok"):
        state = '<b class="off">Not confirmed yet</b>'
    elif status["fails"] >= DOWN_AFTER:
        state = f'<b class="off">Not answering. Last heard {nice_date(status["ok"])}</b>'
    else:
        state = f'<b>On air, checked {nice_date(status["ok"])}</b>'
    return state + link(entry["stream"], "Direct stream", f'{entry["name"]} direct stream')


def show_side(entry, status):
    latest = status.get("latest")
    state = f'<b>Latest {nice_date(latest)}</b>' if latest else '<b class="off">Date not confirmed</b>'
    if status.get("title"):
        state += f'<div class="meta">{episode(status, 90)}</div>'
    links = dict(entry.get("links", {}))
    if not entry["feed"].startswith("bbc:"):
        links["RSS"] = entry["feed"]
    return state + "".join(link(u, n, f'{entry["name"]} on {n}') for n, u in links.items())


def channel_side(entry, status):
    latest = status.get("latest")
    state = f'<b>Latest video {nice_date(latest)}</b>' if latest else '<b class="off">Date not confirmed</b>'
    if status.get("title"):
        state += f'<div class="meta">{episode(status, 90)}</div>'
    return state + link(entry["feed"], "RSS", f'{entry["name"]} on RSS')


def station(entry, status):
    return item(entry, station_side(entry, status))


def show(entry, status):
    return item(entry, show_side(entry, status))


def channel(entry, status):
    return item(entry, channel_side(entry, status))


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
        rows.append((bool(gap and gap > quiet_days), latest, s, episode(entry, 70), gap))
    if not rows:
        return ""
    rows.sort(key=lambda row: row[:2], reverse=True)
    cells = []
    for back, latest, s, title, gap in rows[:NEW_LIMIT]:
        note = f'<b class="back">Back after {gap} days</b>' if back else ""
        day = dt.date.fromisoformat(latest)
        cells.append(f'<li>{note}<a href="#{e(s["id"])}">{e(s["name"])}</a><span>{title}</span><span>{day:%A} {day.day} {day:%B}</span></li>')
    more = f'<p class="more">And {len(rows) - NEW_LIMIT} more in the list below.</p>' if len(rows) > NEW_LIMIT else ""
    return f'<section id="new" class="cards"><h2>New this week</h2><ul>{"".join(cells)}</ul>{more}</section>'


def page(site, title, description, body, script="", path="", card="card.png?v=2",
         card_text="A black vinyl record on yellow, with the words: Drum and bass radio and podcasts, still going strong"):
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
<meta property="og:type" content="website">
<meta property="og:site_name" content="{e(site["domain"])}">
<meta property="og:url" content="https://{e(site["domain"])}/{path}">
<meta property="og:image" content="https://{e(site["domain"])}/{e(card)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(card_text)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="canonical" href="https://{e(site["domain"])}/{path}">
<link rel="icon" href="favicon.ico" sizes="32x32">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="manifest" href="app.webmanifest">
<meta name="theme-color" content="#ffc61a">
<link rel="stylesheet" href="style.css">
</head>
<body>
{body}
{script}<script src="app.js" defer></script>{beacon}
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
            '<p><a href="index.html">Directory</a> &nbsp; <a href="regularity.html">How regularly shows post</a> &nbsp; <a href="privacy.html">Privacy and disclosures</a></p></footer>')


def build_index(site, stations, shows, channels, status, history):
    entries, checked = status["entries"], status["checked"]
    get = lambda s: entries.get(s["id"], {"fails": 0})
    newest = sorted(shows, key=lambda s: get(s).get("latest", ""), reverse=True)
    quiet = [s for s in newest if is_quiet(get(s), checked, site["quiet_after_days"])]
    active = [s for s in newest if s not in quiet]
    used = {t for s in stations + shows + channels for t in s["styles"]}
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
<h1>Drum and bass radio and podcasts, still going strong</h1>
<p>{len(stations)} stations, {len(active)} active shows and {len(channels)} YouTube channels, picked by hand. Streams and feeds last checked on {nice_date(checked)}.</p>
<div class="do"><button type="button" id="share" hidden>Share this list</button>{suggest}</div>
</div></header>
<main class="in">
<div class="tools" role="group" aria-label="Filter the list" hidden><input id="search" type="search" placeholder="Search" aria-label="Search the list">{buttons}</div>
<p id="none" role="status" hidden></p>
{build_new(shows, status, history, site["quiet_after_days"])}
<section id="stations"><h2>Radio stations</h2><p>Streaming around the clock. The name goes to the station; the direct stream opens in your browser or a player such as VLC.</p>
<ul>{"".join(station(s, get(s)) for s in stations)}</ul></section>
<section id="shows"><h2>Podcasts and shows</h2><p>Most recently updated first. See also <a href="regularity.html">how regularly they post</a>.</p>
<ul>{"".join(show(s, get(s)) for s in active)}</ul></section>
<section id="channels"><h2>YouTube channels</h2><p>Where a lot of people first hear a tune. Shorts are left out of the latest video.</p>
<ul>{"".join(channel(s, get(s)) for s in channels)}</ul></section>
{quiet_html}
</main>
{footer(site)}"""
    return page(site, "dnb.show: drum and bass radio and podcasts",
                "A hand-picked directory of drum and bass radio stations and podcasts, checked to make sure they are still going.",
                body, '<script src="share.js"></script><script src="filter.js"></script>')


def regularity(show_id, status, history):
    """Return (days posted, longest gap, whether the gap is a minimum, days on record) for the past 52 weeks.

    The gap includes the silence running up to today, and one that began before the window.
    When the record starts mid-silence, the true gap is longer than we can see, so it is a minimum.
    """
    checked = status["checked"]
    dates = history["episodes"].get(show_id, [])
    latest = status["entries"].get(show_id, {}).get("latest")
    if not dates and latest:
        dates = [latest]
    span = WEEKS * 7
    since = history["since"].get(show_id)
    points = ([since] if since and dates and since < dates[0] else []) + dates
    gaps = [(days_between(a, b), a not in dates) for a, b in zip(points, points[1:] + [checked]) if days_between(b, checked) < span]
    gap, minimum = max(gaps, default=(None, False))
    return (sum(days_between(d, checked) < span for d in dates), gap, minimum,
            min(span, days_between(since, checked)) if since else 0)


def strip(name, show_id, checked, history, recorded):
    """One mark per week with a post. The thin line covers the weeks we have a record for."""
    weeks = {}
    for d in history["episodes"].get(show_id, []):
        week = days_between(d, checked) // 7
        if week < WEEKS:
            weeks[week] = weeks.get(week, 0) + 1
    step = 100 / WEEKS
    marks = []
    for week, days in sorted(weeks.items(), reverse=True):
        start = dt.date.fromisoformat(checked) - dt.timedelta(days=week * 7 + 6)
        label = f"Week from {start.day} {start:%B %Y}: posted on {days} day{'s' if days > 1 else ''}"
        marks.append(f'<rect class="on" x="{(WEEKS - 1 - week) * step + 0.2:.2f}%" width="{step - 0.4:.2f}%" height="100%" rx="2"><title>{label}</title></rect>')
    left = 100 - recorded / (WEEKS * 7) * 100
    return (f'<svg class="strip" role="img" aria-label="{e(name)}: posted in {len(weeks)} of the past {WEEKS} weeks">'
            f'<rect class="rec" x="{left:.2f}%" y="9" width="{100 - left:.2f}%" height="2"/>{"".join(marks)}</svg>')


def month_axis(checked):
    end = dt.date.fromisoformat(checked)
    labels = []
    for back in range(12, -1, -1):
        year, month = divmod(end.year * 12 + end.month - 1 - back, 12)
        first = dt.date(year, month + 1, 1)
        x = 100 - ((end - first).days + 1) / (WEEKS * 7) * 100
        if 0 <= x <= 95:
            labels.append(f'<text x="{x:.2f}%" y="14">{first:%b}</text>')
    return f'<div class="row axis" aria-hidden="true"><svg class="strip">{"".join(labels)}</svg></div>'


def build_regularity(site, shows, status, history):
    checked = status["checked"]
    groups = {title: [] for _, title in GAP_GROUPS}
    early = []
    for s in shows:
        posted, gap, minimum, recorded = regularity(s["id"], status, history)
        row = (gap if gap is not None else 9999, s["name"].lower(), s, posted, gap, minimum, recorded)
        if gap is None or (recorded < MIN_RECORD_DAYS and gap <= 120):
            early.append(row)
        else:
            groups[next(title for limit, title in GAP_GROUPS if limit is None or gap <= limit)].append(row)

    def rows(group):
        out = []
        for _, _, s, posted, gap, minimum, recorded in sorted(group, key=lambda r: r[:2]):
            if group is early:
                text = f'On record since {nice_date(history["since"][s["id"]])}' if s["id"] in history["since"] else "No record yet"
            else:
                text = f'Longest gap {"over " if minimum else ""}{gap} days<span>Posted on {posted} day{"" if posted == 1 else "s"}</span>'
            out.append(f'<div class="row"><a href="index.html#{e(s["id"])}">{e(s["name"])}</a>{strip(s["name"], s["id"], checked, history, recorded)}<p>{text}</p></div>')
        return month_axis(checked) + "".join(out)

    sections = "".join(f"<h2>{title}</h2>{rows(group)}" for title, group in groups.items() if group)
    if early:
        sections += f"<h2>Too early to say</h2><p>These feeds list only recent episodes, so there are under {MIN_RECORD_DAYS} days on record so far.</p>{rows(early)}"
    steady = len(groups[GAP_GROUPS[0][1]])
    body = f"""<main class="in text reg">
<h1>How regularly shows post</h1>
<p>{steady} of {len(shows)} shows never went quiet for more than three weeks in the past year. Each mark is a week with something new, and a blank stretch is a break. Shows are ordered by their longest gap, including any gap running now.</p>
{sections}
<h2>About these dates</h2>
<p>Dates come from each show's own feed, up to {nice_date(checked)}. The thin line shows how far back our record goes. Where it is missing, we have no data, which is not the same as silence. Some labels post single tracks in the same feed, and those can count as posts.</p>
</main>
{footer(site)}"""
    return page(site, "How regularly drum and bass shows post: dnb.show",
                "A year of posting history for every drum and bass podcast and show on dnb.show, ordered by longest gap.", body, path="regularity.html")


def year_section(entry, status, history):
    """A show's past year of posts, for its own page."""
    posted, gap, minimum, recorded = regularity(entry["id"], status, history)
    since = history["since"].get(entry["id"])
    if not since:
        return ""
    days = f'{posted} day{"" if posted == 1 else "s"}'
    period = "in the past year" if recorded >= WEEKS * 7 else f"since {nice_date(since)}, when our record starts"
    text = f"Posted on {days} {period}." if posted else f"Nothing posted {period}."
    if gap is not None and recorded >= MIN_RECORD_DAYS:
        text += f' The longest gap was {"over " if minimum else ""}{gap} days.'
    return (f'<section id="year"><h2>The past year</h2><p>{text} Each mark is a week with something new. '
            f'<a href="regularity.html">Compare every show</a>.</p>{month_axis(status["checked"])}'
            f'{strip(entry["name"], entry["id"], status["checked"], history, recorded)}</section>')


def more_like(entry, kind, listings, status, quiet_days):
    """Other working listings, closest in style first, then the same kind, then the next along so every page gets its turn."""
    everything = [(k, other) for k in KINDS for other in listings[k]]
    here = everything.index((kind, entry))
    ranked = []
    for place, (k, other) in enumerate(everything):
        known = status["entries"].get(other["id"], {"fails": 0})
        if other is entry or other.get("archive") or known["fails"] >= DOWN_AFTER or is_quiet(known, status["checked"], quiet_days):
            continue
        mine, theirs = set(entry["styles"]), set(other["styles"])
        closeness = len(mine & theirs) / (len(mine | theirs) or 1)
        ranked.append((-closeness, k != kind, (place - here) % len(everything), k, other))
    return [(k, other) for _, _, _, k, other in sorted(ranked, key=lambda row: row[:3])[:MORE_LIMIT]]


def build_entry(site, entry, kind, listings, status, history):
    """A listing's own page, at dnb.show/ID."""
    name, known = entry["name"], status["entries"].get(entry["id"], {"fails": 0})
    what, action, heading, _ = KINDS[kind]
    side = {"stations": station_side, "shows": show_side, "channels": channel_side}[kind](entry, known)
    styles = f'<p class="meta">{e(", ".join(STYLES[s] for s in entry["styles"]))}</p>' if entry["styles"] else ""
    more = "".join(f'<li><a href="{e(o["id"])}">{e(o["name"])}</a><span>{e(o["about"])}</span><span>{KINDS[k][3]}</span></li>'
                   for k, o in more_like(entry, kind, listings, status, site["quiet_after_days"]))
    mail = site["contact_email"]
    yours = (f'<section id="yours"><h2>Is this yours?</h2><p>{e(site["domain"])} is an independent list, not run by or affiliated with {e(name)}. '
             f'If something here is wrong, or you want it changed or removed, email <a href="mailto:{e(mail)}">{e(mail)}</a>.</p></section>') if mail else ""
    picture = ROOT / "assets" / "cards" / f'{entry["id"]}.png'
    # The fingerprint makes sharing sites fetch a card again when it changes.
    card = {"card": f'cards/{entry["id"]}.png?v={hashlib.sha256(picture.read_bytes()).hexdigest()[:8]}',
            "card_text": f"A black vinyl record on yellow, with the words: {name}. {what}."} if picture.exists() else {}
    body = f"""<header class="top">{disc()}<div class="in">
<p class="home"><a href="./">{e(site["domain"])}</a></p>
<h1>{e(name)}</h1>
<p>{e(entry["about"])}</p>
<div class="do"><a class="go" href="{e(entry["url"])}">{action}</a><button type="button" id="share" hidden>Share</button></div>
</div></header>
<main class="in">
<section id="now"><h2>{heading}</h2><div class="side">{side}</div>{styles}</section>
{year_section(entry, status, history) if kind == "shows" else ""}
<section id="more" class="cards"><h2>More to try</h2><ul>{more}</ul><p class="more"><a href="./">See the whole list</a></p></section>
{yours}
</main>
{footer(site)}"""
    return page(site, f"{name}: {what[0].lower()}{what[1:]} | {site['domain']}",
                f'{entry["about"]} Listed on {site["domain"]}, a hand-picked directory of drum and bass radio and podcasts.',
                body, '<script src="share.js"></script>', entry["id"], **card)


def build_sitemap(site, paths):
    urls = "".join(f"<url><loc>https://{e(site['domain'])}/{e(p)}</loc></url>\n" for p in paths)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


def build_privacy(site, youtube=False):
    """The analytics wording follows the same setting that adds the analytics script."""
    domain, mail = e(site["domain"]), e(site["contact_email"])
    if site["cloudflare_analytics_token"]:
        analytics = """<p>This site uses Cloudflare Web Analytics to count visits. A small script from Cloudflare runs on each page and reports things like the page viewed, the site that referred you, your country, browser and device type, and how fast the page loaded.</p>
<p>Cloudflare says the service does not use cookies or local storage to collect these figures, and does not fingerprint visitors. Like any web request, loading the script gives Cloudflare your IP address. We see only totals, not individuals. We use them to learn which parts of the list are useful.</p>
<p>If you block the script, the site works just the same. See <a href="https://www.cloudflare.com/web-analytics/">Cloudflare Web Analytics</a> and <a href="https://www.cloudflare.com/privacypolicy/">Cloudflare's privacy policy</a>.</p>"""
    else:
        analytics = "<p>This site does not currently use any analytics.</p>"
    videos = """<h2>YouTube</h2>
<p>The latest video for each channel comes from YouTube API Services, which our automatic check asks for it. Your browser does not contact YouTube until you follow a link there. Then <a href="https://www.youtube.com/t/terms">YouTube's terms</a> and the <a href="https://policies.google.com/privacy">Google privacy policy</a> apply.</p>
""" if youtube else ""
    contact = f'<h2>Contact</h2><p>Questions, corrections, or a listing you want changed or removed: <a href="mailto:{mail}">{mail}</a>. If you email us, we use your address only to reply.</p>' if mail else ""
    body = f"""<main class="in text">
<h1>Privacy and disclosures</h1>
<p>Last updated {nice_date(site["privacy_updated"])}.</p>
<h2>In short</h2>
<p>{domain} sets no cookies, shows no ads, has no accounts and does not sell or share personal information for advertising.</p>
<h2>Analytics</h2>
{analytics}
{videos}<h2>Stars and sharing</h2>
<p>When you star something, the list of stars is saved in your own browser, using local storage. It is never sent to us, and it does not follow you to other devices. Unstar everything or clear this site's data in your browser to remove it.</p>
<p>Share buttons open your device's own share menu or copy a link. There are no social media widgets here.</p>
<h2>Offline copy</h2>
<p>Your browser saves a copy of this site's main pages, and any others you open, so they can open without a connection, whether or not you install it as an app. The copy stays on your device. Clear this site's data in your browser to remove it.</p>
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
    return page(site, "Privacy and disclosures: dnb.show", "What dnb.show collects, who hosts it and how listings are chosen.", body, path="privacy.html")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true", help="fail if anything needed for publishing is missing")
    args = parser.parse_args()
    load = lambda name: json.loads((ROOT / "data" / f"{name}.json").read_text("utf8"))
    site, stations, shows, channels, status, history = (load(n) for n in ("site", "stations", "shows", "channels", "status", "history"))
    if not site["contact_email"]:
        message = "contact_email is empty in data/site.json. The privacy page needs a way to reach you."
        if args.release:
            raise SystemExit(message)
        print("Note:", message)
    dist = ROOT / "dist"
    shutil.rmtree(dist, ignore_errors=True)
    shutil.copytree(ROOT / "assets", dist)
    write = lambda name, text: (dist / name).write_text(text, "utf8", newline="\n")
    write("index.html", build_index(site, stations, shows, channels, status, history))
    write("regularity.html", build_regularity(site, shows, status, history))
    write("privacy.html", build_privacy(site, any("source" in entry for entry in status["entries"].values())))
    listings = {"stations": stations, "shows": shows, "channels": channels}
    for kind, entries in listings.items():
        for entry in entries:
            write(f'{entry["id"]}.html', build_entry(site, entry, kind, listings, status, history))
            if not (ROOT / "assets" / "cards" / f'{entry["id"]}.png').exists():
                print(f'Note: {entry["id"]} has no share card, so it uses the main one. Run cards.py to draw it.')
    write("sitemap.xml", build_sitemap(site, ["", "regularity.html", "privacy.html"] + [s["id"] for s in stations + shows + channels]))
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: https://{site['domain']}/sitemap.xml\n")
    write("CNAME", site["domain"] + "\n")
    print(f"Built {len(stations)} stations and {len(shows)} shows and {len(channels)} channels into {dist}")


if __name__ == "__main__":
    main()
