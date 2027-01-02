import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "logger"))
import backup
import listen


class LoggerTests(unittest.TestCase):
    def setUp(self):
        self.db = listen.connect(":memory:")
        self.addCleanup(self.db.close)

    def rows(self, query):
        return self.db.execute(query).fetchall()

    def test_reads_each_kind_of_server(self):
        ice = {"icestats": {"source": [{"listeners": 35, "title": "A  - B"}, {"listeners": 14}, {"listenurl": "x"}]}}
        self.assertEqual(listen.read_icecast(json.dumps(ice)), (49, "A - B", None, None))
        self.assertEqual(listen.read_icecast(json.dumps({"icestats": {"source": {"listeners": 4}}}))[0], 4)
        self.assertEqual(listen.read_shoutcast('{"currentlisteners": 42, "songtitle": "X"}')[:2], (42, "X"))
        self.assertEqual(listen.read_shoutcast1("<html><body>9,1,24,1000,8,80,One, Two</body></html>")[:2], (9, "One, Two"))

    def test_server_without_a_stream_is_a_failure_not_zero(self):
        for reader, body in ((listen.read_icecast, '{"icestats": {}}'), (listen.read_shoutcast1, "<body>0,0,24,1000,0,80,</body>")):
            with self.assertRaises(ValueError):
                reader(body)
        listen.store(self.db, 100, "s", None, "down")
        self.assertEqual(self.rows("SELECT listeners, error FROM samples"), [(None, "down")])

    def test_repeated_history_is_counted_once_and_length_is_corrected(self):
        for at, seconds in ((100, None), (280, 360)):
            listen.store(self.db, at, "s", (5, "A - T", False, [(90, "A", "T", seconds, 0)]), None)
        self.assertEqual(self.rows("SELECT started, seconds FROM plays"), [(90, 360)])

    def test_title_changes_become_plays_even_across_a_failed_reading(self):
        for at, title in ((1, "A - One"), (2, "A - One"), (3, None), (4, "A - One"), (5, "B - Two")):
            listen.store(self.db, at, "s", (1, title, None, None) if title else None, None if title else "down")
        self.assertEqual(self.rows("SELECT started, artist, title FROM plays ORDER BY 1"), [(1, "A", "One"), (5, "B", "Two")])

    def test_backup_never_replaces_good_copies_with_a_bad_one(self):
        with tempfile.TemporaryDirectory() as name:
            folder = pathlib.Path(name)

            def fetched(rows):
                db = listen.connect(folder / "incoming.db")
                db.executemany("INSERT INTO samples (at, station) VALUES (?, 's')", [(i,) for i in range(rows)])
                db.commit()
                db.close()
                return folder / "incoming.db"

            for day in range(1, 17):
                backup.accept(fetched(day), folder, f"2027-01-{day:02}")
            kept = sorted(path.name for path in folder.glob("listening-*.db"))
            self.assertEqual((len(kept), kept[0]), (backup.KEEP, "listening-2027-01-03.db"))
            with self.assertRaises(ValueError):
                backup.accept(fetched(3), folder, "2027-01-17")
            (folder / "incoming.db").write_bytes(b"not a database" * 100)
            with self.assertRaises(Exception):
                backup.accept(folder / "incoming.db", folder, "2027-01-17")
            self.assertEqual(sorted(path.name for path in folder.glob("listening-*.db")), kept)

    def test_sources_are_listed_stations_or_their_side_channels(self):
        known = {s["id"] for s in json.loads((ROOT / "data" / "stations.json").read_text("utf8"))}
        sources = json.loads((ROOT / "logger" / "sources.json").read_text("utf8"))
        self.assertEqual(len({s["id"] for s in sources}), len(sources))
        for source in sources:
            self.assertIn(source["kind"], listen.READERS)
            self.assertTrue(source["id"] in known or source["id"].startswith("dnbradio-"), source["id"])
