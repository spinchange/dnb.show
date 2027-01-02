import datetime as dt
import io
import json
import pathlib
import re
import sys
import unittest
import unittest.mock
import urllib.error

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import build
import check
import monthly

NOW = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
FEED = """<rss><channel><link>https://example.com/show</link>
<item><title>Podcast 1</title><link>https://example.com/show/</link><pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>A single</title><link>https://example.com/single</link><pubDate>Fri, 18 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Podcast 9 from the future</title><pubDate>Fri, 04 Jun 2027 10:00:00 GMT</pubDate></item>
</channel></rss>"""
SITE = {"domain": "dnb.show", "contact_email": "a@example.com", "cloudflare_analytics_token": "",
        "privacy_updated": "2027-01-01", "quiet_after_days": 120}


def load(name):
    return json.loads((ROOT / "data" / f"{name}.json").read_text("utf8"))


class MonthlyTests(unittest.TestCase):
    STATION = {"id": "s", "name": "Station", "url": "https://s.test/"}
    SHOW = {"id": "p", "name": "Show", "url": "https://p.test/", "links": {"Spotify": "https://x.test/"}}

    def report(self, station, show, results=(), today=dt.date(2027, 2, 1), checked="2027-02-01"):
        status = {"checked": checked, "entries": {"s": station, "p": show, "c": {"fails": 0, "latest": "2020-12-19"}}}
        return monthly.report([self.STATION], [self.SHOW], [{"id": "c", "name": "Old channel", "url": "https://c.test/", "archive": True}], status, list(results), 120, today)

    def test_lists_only_what_needs_attention(self):
        fine = self.report({"ok": "2027-02-01", "fails": 2}, {"ok": "2027-02-01", "fails": 0, "latest": "2027-01-20"},
                           [("Station", "https://s.test/", "ok", "")])
        self.assertIn("1 of 1 links opened normally", fine)
        self.assertEqual(fine.count("## "), 1)
        bad = self.report({"ok": "2027-01-10", "fails": 3}, {"ok": "2027-02-01", "fails": 0, "latest": "2026-09-01"},
                          [("Station", "https://s.test/", "broken", "error 404")])
        for text in ("last heard 10 January 2027", "latest episode 1 September 2026", "- [ ] [Station](https://s.test/): error 404"):
            self.assertIn(text, bad)

    def test_quarterly_search_and_stalled_daily_check(self):
        good = {"ok": "2027-02-01", "fails": 0, "latest": "2027-01-20"}
        self.assertNotIn("Quarterly", self.report(good, good))
        self.assertIn("Quarterly", self.report(good, good, today=dt.date(2027, 4, 1), checked="2027-04-01"))
        self.assertIn("daily check last ran on 20 January", self.report(good, good, checked="2027-01-20"))

    def test_every_link_is_covered(self):
        self.assertEqual([label for label, _ in monthly.page_links([self.STATION], [self.SHOW])], ["Station", "Show", "Show on Spotify"])

    def test_probe_tells_moved_refused_and_broken_apart(self):
        def reply(landed):
            response = unittest.mock.MagicMock()
            response.__enter__.return_value.geturl.return_value = landed
            return response
        http = lambda code: urllib.error.HTTPError("https://s.test", code, "", {}, None)
        for answer, kind in ((reply("https://www.s.test/home"), "ok"), (reply("https://blog.s.test/"), "ok"),
                             (reply("https://parked.test/"), "moved"), (reply("https://nots.test/"), "moved"),
                             (http(403), "refused"), (http(404), "broken"), (urllib.error.URLError(TimeoutError()), "broken")):
            with unittest.mock.patch("urllib.request.urlopen", side_effect=[answer]):
                self.assertEqual(monthly.probe_once("https://s.test/")[0], kind)


class CheckTests(unittest.TestCase):
    def test_latest_episode_ignores_future_dates(self):
        self.assertEqual(check.find_episodes(FEED, now=NOW)[0], ("2026-12-18", "A single", "https://example.com/single"))

    def test_match_skips_items_that_are_not_episodes(self):
        self.assertEqual(check.find_episodes(FEED, "podcast", NOW)[0], ("2026-12-04", "Podcast 1", ""))

    def test_latest_video_passes_over_shorts(self):
        video = lambda id, day, length: {"id": id, "snippet": {"publishedAt": f"{day}T10:00:00Z", "title": "A  B"}, "contentDetails": {"duration": length}}
        short, full, upcoming = video("s", "2026-12-28", "PT2M59S"), video("f", "2026-12-20", "PT1H2S"), video("u", "2027-01-01", "P0D")
        self.assertEqual(check.find_videos([short, upcoming, full]), {"latest": "2026-12-20", "title": "A B",
                         "link": "https://www.youtube.com/watch?v=f", "source": "YouTube API"})
        self.assertEqual(check.find_videos([short])["latest"], "2026-12-28")

    def test_channel_is_read_through_the_api_without_exposing_the_key(self):
        asked = []

        def reply(request, timeout):
            asked.append(request)
            items = [{"contentDetails": {"videoId": "v"}}] if "playlistItems" in request.full_url else [
                {"id": "v", "snippet": {"publishedAt": "2026-12-20T10:00:00Z", "title": "T"}, "contentDetails": {"duration": "PT5M"}}]
            return io.BytesIO(json.dumps({"items": items}).encode())
        with unittest.mock.patch("urllib.request.urlopen", side_effect=reply):
            found, error, _ = check.check_channel(load("channels")[0], "SECRET")
        self.assertEqual((found["latest"], error), ("2026-12-20", None))
        self.assertTrue(all(r.full_url.startswith("https://www.googleapis.com/youtube/v3/") and "SECRET" not in r.full_url for r in asked))
        self.assertIn("playlistId=UU", asked[0].full_url)

    def test_privacy_page_mentions_youtube_only_when_it_is_used(self):
        self.assertNotIn("YouTube API", build.build_privacy(SITE))
        self.assertIn("YouTube API Services", build.build_privacy(SITE, youtube=True))

    def test_bbc_ignores_episodes_not_broadcast_yet(self):
        page = '"release":{"date":"2026-12-26T00:00:00Z"} "release":{"date":"2027-01-09T00:00:00Z"}'
        self.assertEqual(check.find_bbc(page, "2027-01-01")[0][0], "2026-12-26")

    def test_web_page_is_not_a_working_stream(self):
        self.assertFalse(check.is_audio("text/html", b"<html>"))

    def test_dead_episode_pages_are_dropped_but_bot_blocks_are_not(self):
        for error, expected in ((None, True), (403, True), (404, False), (TimeoutError(), False)):
            if isinstance(error, int):
                error = urllib.error.HTTPError("https://x.test", error, "", {}, None)
            with unittest.mock.patch.object(check, "fetch", side_effect=[error or ("text/html", b"")]):
                self.assertEqual(check.opens("https://x.test"), expected)

    def test_failure_keeps_last_known_episode(self):
        kept = check.record({"latest": "2026-12-01", "ok": "2026-12-02", "fails": 1}, {}, "timeout", "2027-01-01")
        self.assertEqual((kept["latest"], kept["ok"], kept["fails"]), ("2026-12-01", "2026-12-02", 2))


    def test_history_counts_repeat_checks_and_keeps_old_episodes(self):
        history = {"stations": {}, "episodes": {"a": ["2020-01-01"]}, "since": {}}
        for up in (True, False):
            check.add_to_history(history, "2027-01-01", {"s": up}, {"a": ["2026-12-31", "2019-01-01"]})
        self.assertEqual(history["stations"]["2027-01-01"]["s"], [1, 2])
        self.assertEqual(history["episodes"]["a"], ["2020-01-01", "2026-12-31"])
        self.assertEqual(history["since"]["a"], "2025-01-01")
        self.assertEqual(json.loads(check.dump_history(history)), history)


class BuildTests(unittest.TestCase):
    def test_analytics_script_and_disclosure_always_agree(self):
        for token in ("", "abc123"):
            html = build.build_privacy({**SITE, "cloudflare_analytics_token": token})
            self.assertEqual("beacon.min.js" in html, bool(token))
            self.assertEqual("uses Cloudflare Web Analytics" in html, bool(token))

    def test_station_marked_down_only_after_repeated_failures(self):
        entry = load("stations")[0]
        self.assertIn("On air", build.station(entry, {"ok": "2027-01-01", "fails": 2}))
        self.assertIn("Not answering", build.station(entry, {"ok": "2027-01-01", "fails": 3}))

    def test_feed_titles_are_escaped(self):
        html = build.show(load("shows")[0], {"latest": "2027-01-01", "title": "<script>x</script>", "fails": 0})
        self.assertNotIn("<script>", html)

    def test_new_this_week_lists_recent_shows_and_flags_returns(self):
        shows = [{"id": i, "name": i.upper()} for i in ("weekly", "back", "old")]
        status = {"checked": "2027-01-08", "entries": {
            "weekly": {"latest": "2027-01-07"}, "back": {"latest": "2027-01-02"}, "old": {"latest": "2027-01-01"}}}
        history = {"episodes": {"weekly": ["2026-12-31", "2027-01-07"], "back": ["2026-01-02", "2027-01-02"]}}
        html = build.build_new(shows, status, history, 120)
        self.assertNotIn("OLD", html)
        self.assertLess(html.index("BACK"), html.index("WEEKLY"))
        self.assertEqual(html.count("Back after"), 1)
        self.assertEqual(build.build_new(shows[2:], status, history, 120), "")

    def test_regularity_counts_current_silence_and_gaps_from_before_the_window(self):
        status = {"checked": "2027-01-01", "entries": {"gone": {"latest": "2024-03-21"}}}
        history = {"since": {"a": "2025-01-01", "b": "2025-01-01", "c": "2026-10-01"}, "episodes": {
            "a": ["2026-10-01", "2026-10-08"], "c": ["2026-10-01", "2026-10-08"], "b": ["2025-02-28", "2026-12-20", "2026-12-27"]}}
        self.assertEqual(build.regularity("a", status, history), (2, 638, True, 364))
        self.assertEqual(build.regularity("b", status, history), (2, 660, False, 364))
        self.assertEqual(build.regularity("c", status, history), (2, 85, False, 92))
        self.assertEqual(build.regularity("gone", status, history)[:3], (0, 1016, False))

    def test_every_show_appears_once_on_the_regularity_page(self):
        html = build.build_regularity(SITE, load("shows"), load("status"), load("history"))
        for s in load("shows"):
            self.assertEqual(html.count(f'href="index.html#{s["id"]}"'), 1)

    def test_privacy_page_discloses_saved_stars(self):
        self.assertIn("localStorage", (ROOT / "assets" / "filter.js").read_text("utf8"))
        self.assertIn("local storage", build.build_privacy(SITE))

    def test_shared_links_have_a_unique_target(self):
        html = build.build_index(SITE, load("stations"), load("shows"), load("channels"), load("status"), load("history"))
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))

    def test_episode_title_links_only_to_web_pages(self):
        self.assertEqual(build.episode({"title": "A & B", "link": "https://x.test/?a=1&b=2"}, 90), '<a href="https://x.test/?a=1&amp;b=2">A &amp; B</a>')
        for link in ("", "javascript:alert(1)"):
            self.assertEqual(build.episode({"title": "A", "link": link}, 90), "A")

    def test_installable_and_every_offline_file_exists(self):
        manifest = json.loads((ROOT / "assets" / "app.webmanifest").read_text("utf8"))
        for icon in manifest["icons"]:
            png = (ROOT / "assets" / icon["src"]).read_bytes()
            size = f'{int.from_bytes(png[16:20], "big")}x{int.from_bytes(png[20:24], "big")}'
            self.assertEqual(size, icon["sizes"])
        # One missing file would stop the offline copy from installing at all.
        listed = re.search(r"FILES = \[(.*?)\]", (ROOT / "assets" / "sw.js").read_text("utf8"), re.S)[1]
        for path in re.findall(r"'/([^']*)'", listed):
            self.assertTrue(path in ("", "regularity.html", "privacy.html") or (ROOT / "assets" / path).is_file(), path)
        html = build.build_privacy(SITE)
        for text in ('rel="manifest"', 'src="app.js"', "Offline copy"):
            self.assertIn(text, html)

    def test_every_listing_has_its_own_page(self):
        listings = {kind: load(kind) for kind in build.KINDS}
        names = {s["id"] for entries in listings.values() for s in entries}
        for kind, entries in listings.items():
            for s in entries:
                html = build.build_entry(SITE, s, kind, listings, load("status"), load("history"))
                self.assertIn(f'rel="canonical" href="https://dnb.show/{s["id"]}"', html)
                self.assertIn(f'href="{build.e(s["url"])}"', html)
                self.assertRegex(html, rf'og:image" content="https://dnb.show/cards/{s["id"]}\.png\?v=\w{{8}}"')
                more = re.findall(r'<li><a href="([^"]+)"', html)
                self.assertEqual(len(more), build.MORE_LIMIT)
                self.assertLessEqual(set(more), names - {s["id"]})

    def test_page_works_without_a_card_or_history(self):
        new = {"id": "new", "name": "<New>", "url": "https://n.test/", "feed": "https://n.test/rss", "about": "A & B.", "styles": []}
        html = build.build_entry(SITE, new, "shows", {"stations": [], "shows": [new], "channels": []},
                                 {"checked": "2027-01-01", "entries": {}}, {"episodes": {}, "since": {}})
        self.assertIn("/card.png?v=2", html)
        self.assertNotIn("<New>", html)
        self.assertNotIn("The past year", html)

    def test_suggestions_skip_stations_that_are_down_and_quiet_shows(self):
        make = lambda id: {"id": id, "styles": ["liquid"]}
        listings = {"stations": [make("here"), make("down"), make("up")], "shows": [make("quiet")], "channels": [{**make("old"), "archive": True}]}
        status = {"checked": "2027-01-01", "entries": {"down": {"fails": 3}, "up": {"fails": 0}, "quiet": {"fails": 0, "latest": "2026-01-01"}}}
        found = build.more_like(listings["stations"][0], "stations", listings, status, 120)
        self.assertEqual([s["id"] for _, s in found], ["up"])

    def test_data_is_well_formed(self):
        entries = load("stations") + load("shows") + load("channels")
        self.assertEqual(len({s["id"] for s in entries}), len(entries))
        for s in entries:
            self.assertTrue(s["url"].startswith("http"))
            self.assertLessEqual(set(s["styles"]), set(build.STYLES))
            # The id is the page's address, and must not replace another page.
            self.assertRegex(s["id"], r"^[a-z0-9-]+$")
            self.assertNotIn(s["id"], ("index", "regularity", "privacy", "404", "cards", "fonts"))


if __name__ == "__main__":
    unittest.main()
