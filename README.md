# dnb.show

A hand-picked directory of drum and bass radio stations and podcasts. Static site, Python standard library only, no dependencies.

## Change the list

Edit `data/stations.json`, `data/shows.json` or `data/channels.json` (YouTube), one entry per line. Stations appear in file order. Shows sort themselves by newest episode, and move to "Gone quiet" after `quiet_after_days` without one.

- `styles`: any of `liquid`, `jungle`, `neuro`, `deep`, `talk`, or none.
- `feed`: the RSS feed used for the latest-episode date. For SoundCloud it is `https://feeds.soundcloud.com/users/soundcloud:users:USER_ID/sounds.rss`.
- `match`: optional. Only count feed items whose title matches, for labels that mix singles and podcasts in one feed.

- `archive`: optional, for a finished channel kept for its back catalogue. The monthly review will not report it as quiet.

## Run it

    python check.py
    python build.py
    python -m http.server -d dist
    python -m unittest discover -s tests

`check.py` tests each stream and feed and writes `data/status.json`. It also adds to `data/history.json`: station checks per day as `[passed, total]`, and every episode date seen, going back up to a year in each feed. `since` is how far back each feed let us see, so the regularity page can tell "no data" from "silent". Do not delete the history, since station uptime cannot be rebuilt. A station is only shown as down after three failed checks in a row. Homepages are left to the monthly review. The latest episode's title links to its own page when the feed gives one that opens.

## Listing pages and share cards

Every listing has its own page at `dnb.show/ID`, built from the same data. The id is a public address, so do not change it once published. After adding or renaming a listing, run `python cards.py` (needs Chrome or Edge) to draw its share card, or `python cards.py ID` to redraw one. Without a card, the page uses the main one. The build also writes `sitemap.xml` and `robots.txt`.

GitHub Pages serves `bassdrive.html` at `/bassdrive`. Python's own web server does not, so locally add `.html` to open a listing page.

## YouTube

The latest video for each channel comes from the official YouTube Data API, using the `YOUTUBE_API_KEY` secret in the repository's Actions settings. YouTube's robots.txt and terms rule out reading its pages or channel feeds automatically, so nothing here does. Without the key, the last known videos stay as they are. `feed` in `data/channels.json` gives the channel id, and the RSS link for visitors.

## Monthly review

`.github/workflows/monthly.yml` runs `monthly.py` on the 1st and opens an issue listing stations that are down, shows that have gone quiet, and homepages or other links that are broken or now lead to another site. It changes nothing on the site. Running it again in the same month leaves the existing issue alone and puts the fresh list in the run's summary.

## Installing and offline use

`assets/app.webmanifest` and `assets/sw.js` make the site installable. The service worker always tries the network first and uses its saved copy only when offline or very slow. A new page or asset needed offline must be added to `FILES` in `sw.js`.

## Listener logger

`logger/listen.py` reads the listener counts and current titles that stations publish, and adds them to a SQLite file. GitHub Actions cannot run often or reliably enough, so `logger/install.ps1` schedules it every ten minutes on a Windows machine that stays on. `python logger/listen.py report DATABASE` prints a summary. `logger/backup.py` fetches a checked copy to another machine and keeps 14 days of them. Nothing from it is on the site yet. Counts are totals the stations publish, cover only the servers we can see, and are blank rather than zero when a reading fails.

## Settings

`data/site.json` holds the contact address and the Cloudflare Web Analytics token. Adding the token turns on both the script and its section of the privacy page. Update `privacy_updated` when you do. `build.py --release` refuses to run without a contact address.

## Publishing

`.github/workflows/publish.yml` checks, builds and deploys to GitHub Pages on each push and every morning. In the repository settings, set Pages to deploy from GitHub Actions and the custom domain to `dnb.show`.

The font is Archivo, under the SIL Open Font License (`assets/fonts/OFL.txt`).
