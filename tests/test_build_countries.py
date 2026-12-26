import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "geo"))
import build_countries as bc


class ParseTest(unittest.TestCase):
    def test_shares(self):
        got = bc.shares("Portuguese 71.2% (official), Umbundu 23%, other 3.6%\xa0 (2014 est.)", 30)
        self.assertEqual(got, [{"name": "Portuguese (official)", "percent": "71.2"},
                               {"name": "Umbundu", "percent": "23"},
                               {"name": "other", "percent": "3.6"}])

    def test_shares_stop_at_estimate_and_note(self):
        s = "Hindi 43.6%, other 5.6% (2011 est.); English is the subsidiary official language"
        self.assertEqual([x["name"] for x in bc.shares(s, 30)], ["Hindi", "other"])
        s = "Italian (official), German (parts of Trentino-Alto Adige, mostly) note: data"
        self.assertEqual(bc.shares(s, 30), [
            {"name": "Italian (official)", "percent": None},
            {"name": "German (parts of Trentino-Alto Adige, mostly)", "percent": None}])

    def test_shares_remarks_after_semicolon(self):
        s = ("Hindi 43.6%, other 5.6%;&nbsp; English is the subsidiary official language but is"
             " the most important one for national, political, and commercial communication"
             " (2011 est.)")
        self.assertEqual(bc.shares(bc.clean(s), 30), [
            {"name": "Hindi", "percent": "43.6"}, {"name": "other", "percent": "5.6"},
            {"name": "English is the subsidiary official language but is the most important one"
                     " for national, political, and commercial communication",
             "percent": None, "remark": True}])
        self.assertEqual(bc.shares("Malay 68.8%; note - data represent language spoken at home", 30)
                         [1]["name"], "data represent language spoken at home")

    def test_shares_limit_and_less_than(self):
        self.assertEqual(bc.shares("a 1%, b <0.1%, c 2%", 2),
                         [{"name": "a", "percent": "1"}, {"name": "b", "percent": "<0.1"}])

    def test_items(self):
        self.assertEqual(bc.items("tourism, machinery, iron and steel (2020)", 2),
                         ["tourism", "machinery"])

    def test_dms(self):
        self.assertEqual(bc.dms("31 46 N, 35 14 E"), (31.7667, 35.2333))
        self.assertEqual(bc.dms("34 36 S, 58 22 W"), (-34.6, -58.3667))
        self.assertIsNone(bc.dms(None))

    def test_nearest_zone(self):
        zones = [(40.7, -74.0, "America/New_York"), (34.05, -118.25, "America/Los_Angeles")]
        self.assertEqual(bc.nearest_zone(zones, (38.9, -77.0)), "America/New_York")
        self.assertEqual(bc.nearest_zone(zones, None), "America/New_York")
        self.assertIsNone(bc.nearest_zone([], (0, 0)))


if __name__ == "__main__":
    unittest.main()
