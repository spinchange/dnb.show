import datetime as dt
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


class CheckTests(unittest.TestCase):
    def test_latest_episode_ignores_future_dates(self):
        self.assertEqual(check.find_episodes(FEED, now=NOW)[0], ("2026-12-18", "A single", "https://example.com/single"))

    def test_match_skips_items_that_are_not_episodes(self):
        self.assertEqual(check.find_episodes(FEED, "podcast", NOW)[0], ("2026-12-04", "Podcast 1", ""))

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
        html = build.build_index(SITE, load("stations"), load("shows"), load("status"), load("history"))
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))

    def test_episode_title_links_only_to_web_pages(self):
        self.assertEqual(build.episode({"title": "A & B", "link": "https://x.test/?a=1&b=2"}, 90), '<a href="https://x.test/?a=1&amp;b=2">A &amp; B</a>')
        for link in ("", "javascript:alert(1)"):
            self.assertEqual(build.episode({"title": "A", "link": link}, 90), "A")

    def test_data_is_well_formed(self):
        entries = load("stations") + load("shows")
        self.assertEqual(len({s["id"] for s in entries}), len(entries))
        for s in entries:
            self.assertTrue(s["url"].startswith("http"))
            self.assertLessEqual(set(s["styles"]), set(build.STYLES))


if __name__ == "__main__":
    unittest.main()
