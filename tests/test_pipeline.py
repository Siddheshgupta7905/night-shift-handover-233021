import csv
import json
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from app import ROOT, api, build, output
from analysis import incidents_for, load_windows, runs, sleeping
from ingest import DAY, FIELDS, SLOTS, canonical, instant, stamp
from rules import Rules, gb

BASE = Rules.read(ROOT / "rules.json")


def reading(seq, slot, counter=10, cell="A-1", prb="10", available=300):
    return [str(seq), stamp(slot), cell, str(counter), prb, "0", "0", "0", str(available)]


class StreamTests(unittest.TestCase):
    def test_out_of_order_largest_sequence_and_eof(self):
        rows = [reading(1, 0), reading(2, 24), reading(10, 0, 42), reading(5, 0, 21),
                reading(11, 25), reading(12, 3)]
        winners = list(canonical(rows))
        self.assertEqual([r[1] for r in winners], [0, 3, 24, 25])
        self.assertEqual(winners[0][2:4], (10, 42))

    def test_stream_emits_before_eof(self):
        def rows():
            yield reading(1, 0)
            yield reading(2, 25)
            raise AssertionError("Unnecessary read past the watermark")
        self.assertEqual(next(canonical(rows()))[1], 0)

    def test_beyond_watermark_is_an_error(self):
        with self.assertRaises(ValueError):
            list(canonical([reading(1, 25), reading(2, 0)]))

    def test_first_reset_and_unchanged(self):
        self.assertEqual([BASE.volume(a,b,{},0) for a,b in
                          [(None,80),(80,105),(105,4),(4,4)]], [0,25,4,0])
        self.assertEqual(gb(1_005_000_000), "1.01")

    def test_prb_units_and_blanks(self):
        self.assertIsNone(BASE.prb("", "CHARLIE"))
        self.assertEqual(BASE.prb("0.1234", "CHARLIE"), Decimal("12.34"))
        self.assertEqual(BASE.prb("0.75", "BRAVO"), Decimal("0.75"))
        self.assertEqual(BASE.prb("0", "ALPHA"), 0)


class IncidentTests(unittest.TestCase):
    def test_missing_and_partial_break_runs(self):
        vals = [0, None, 0, 30, 0, 0, 300, 0]
        result = list(runs(v is not None and BASE.down(v) for v in vals))
        self.assertEqual(result, [(0,1),(2,3),(4,6),(7,8)])
        found = incidents_for([("A",a,b,"A-1") for a,b in result], {}, BASE)
        self.assertEqual([(i["start"],i["end"]) for i in found], [(4,6)])

    def test_site_transitivity_strict_overlap_and_singletons(self):
        outages = [("A",1,4,"A-1"), ("A",3,6,"A-2"), ("A",5,7,"A-3"),
                   ("A",7,9,"A-1"), ("B",1,6,"B-2"), ("A",9,10,"A-3")]
        events = incidents_for(outages, {}, BASE)
        self.assertEqual([(i["site_id"],i["start"],i["end"]) for i in events],
                         [("A",1,7),("B",1,6),("A",7,9)])
        self.assertEqual(len(incidents_for(outages, {}, replace(BASE, merge_touching=True))), 2)

    def test_planning_must_cover_merged_event_in_one_window(self):
        runs = [("A",1,4,"A-1"),("A",3,6,"A-2")]
        split = {"A":[(instant(1),instant(4),"T1","one"),(instant(3),instant(6),"T2","two")]}
        self.assertFalse(incidents_for(runs, split, BASE)[0]["planned"])
        exact = {"A":[(instant(1),instant(6),"T","work")]}
        self.assertTrue(incidents_for(runs, exact, BASE)[0]["planned"])

    def test_ist_midnight_rollover(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "m.csv"
            p.write_text("ticket,site_id,activity,start_ist,end_ist\n"
                         "T,A,work,2026-12-08 01:30,2026-12-08 04:30\n")
            self.assertEqual(load_windows(p)["A"][0][:2], (instant(240),instant(276)))


class SleepTests(unittest.TestCase):
    def test_day_one_evidence_and_gaps(self):
        states = ["o"] * SLOTS
        traffic, users, avail = [100]*SLOTS, [20]*SLOTS, [300]*SLOTS
        a, b = DAY+10, DAY+22
        traffic[a:b] = users[a:b] = [0]*12

        def findings():
            return list(sleeping("A",states,traffic,users,avail,BASE))

        self.assertEqual(findings()[0]["slots"], 12)
        avail[a+4] = 299
        self.assertFalse(findings())
        avail[a+4] = 300
        traffic[a+3] = None
        self.assertFalse(findings())
        traffic[a+3] = 0
        traffic[10:22] = users[10:22] = [0]*12
        self.assertFalse(findings())


class EndToEndTests(unittest.TestCase):
    def test_two_workers_replay_and_api(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data/"cells.csv").write_text(
                "cell_id,site_id,cluster,vendor,band_mhz,status,decommissioned_at\n"
                "A-1,A,CL-01,ALPHA,700,active,\n"
                "B-1,B,CL-02,CHARLIE,700,decommissioned,2026-12-07T00:10:00Z\n")
            (data/"maintenance.csv").write_text("ticket,site_id,activity,start_ist,end_ist\n")
            with (data/"kpi_5min.csv").open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow(FIELDS.split(","))
                w.writerows([reading(1,0,90), reading(2,0,30,"B-1","0.5"), reading(3,3,3,available=0),
                             reading(4,2,100,available=0),reading(5,2,130,prb="",available=0),
                             reading(6,1,50,"B-1","0.0")])
            cache = data/"cache"
            single = build(data,data/"single",1,False,BASE)
            doc = build(data,cache,2,False,BASE)
            self.assertEqual(single,doc)
            summary = doc["summary"]
            self.assertEqual(summary["clean_readings"],5)
            self.assertEqual(summary["traffic_bytes"],63)
            self.assertEqual(summary["mean_prb_pct"],"17.50")
            self.assertEqual(summary["counter_resets"],1)
            self.assertEqual(summary["unplanned"],1)
            self.assertEqual(doc["cells"][0]["states"][:4],"o.uu")
            self.assertEqual(doc["cells"][1]["states"][:4],"ooxx")
            revised = build(data,cache,2,True,replace(BASE,min_down_slots=3))
            self.assertEqual(revised["summary"]["unplanned"],0)
            for route in ("summary","cells","incidents","sleepers","traffic_bytes","report","unknown"):
                code, obj = api(doc,"/api/"+route)
                self.assertEqual(code,404 if route=="unknown" else 200)
                self.assertEqual(obj["handover_ref"],"NOC-2561")
            output(doc, data/"out")
            self.assertEqual(json.loads((data/"out/report.json").read_text()),doc)
            self.assertIn("NOC-2561",(data/"out/console.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
