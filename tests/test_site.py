import datetime as dt
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import build
import check

NOW = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
FEED = """<rss><channel>
<item><title>Podcast 1</title><pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>A single</title><pubDate>Fri, 18 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Podcast 9 from the future</title><pubDate>Fri, 04 Jun 2027 10:00:00 GMT</pubDate></item>
</channel></rss>"""
SITE = {"domain": "dnb.show", "contact_email": "a@example.com", "cloudflare_analytics_token": "",
        "privacy_updated": "2027-01-01", "quiet_after_days": 120}


def load(name):
    return json.loads((ROOT / "data" / f"{name}.json").read_text("utf8"))


class CheckTests(unittest.TestCase):
    def test_latest_episode_ignores_future_dates(self):
        self.assertEqual(check.latest_episode(FEED, now=NOW), ("2026-12-18", "A single"))

    def test_match_skips_items_that_are_not_episodes(self):
        self.assertEqual(check.latest_episode(FEED, "podcast", NOW), ("2026-12-04", "Podcast 1"))

    def test_bbc_ignores_episodes_not_broadcast_yet(self):
        page = '"release":{"date":"2026-12-26T00:00:00Z"} "release":{"date":"2027-01-09T00:00:00Z"}'
        self.assertEqual(check.latest_bbc(page, "2027-01-01")[0], "2026-12-26")

    def test_web_page_is_not_a_working_stream(self):
        self.assertFalse(check.is_audio("text/html", b"<html>"))

    def test_failure_keeps_last_known_episode(self):
        kept = check.record({"latest": "2026-12-01", "ok": "2026-12-02", "fails": 1}, {}, "timeout", "2027-01-01")
        self.assertEqual((kept["latest"], kept["ok"], kept["fails"]), ("2026-12-01", "2026-12-02", 2))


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

    def test_privacy_page_discloses_saved_stars(self):
        self.assertIn("localStorage", (ROOT / "assets" / "filter.js").read_text("utf8"))
        self.assertIn("local storage", build.build_privacy(SITE))

    def test_shared_links_have_a_unique_target(self):
        html = build.build_index(SITE, load("stations"), load("shows"), load("status"))
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))

    def test_data_is_well_formed(self):
        entries = load("stations") + load("shows")
        self.assertEqual(len({s["id"] for s in entries}), len(entries))
        for s in entries:
            self.assertTrue(s["url"].startswith("http"))
            self.assertLessEqual(set(s["styles"]), set(build.STYLES))


if __name__ == "__main__":
    unittest.main()
