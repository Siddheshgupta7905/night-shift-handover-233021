import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import ROOT, api, build, output
from change import apply_change, write_note
from ingest import FIELDS, stamp
from rules import Rules

BASE = Rules.read(ROOT / "rules.json")


def row(seq, t, counter, available=300, cid="A-1"):
    return (seq, stamp(t), cid, counter, "3.5", 1, 0, 1, available)


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS.split(","))
        writer.writerows(rows)


class ChangeTests(unittest.TestCase):
    def test_late_merge_incremental_and_replay(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root/"cells.csv").write_text(
                "cell_id,site_id,cluster,vendor,band_mhz,status,decommissioned_at\n"
                "A-1,A,X,ALPHA,700,active,\nB-1,B,X,ALPHA,700,active,\n")
            (root/"maintenance.csv").write_text("ticket,site_id,activity,start_ist,end_ist\n")
            source, late = root/"kpi_5min.csv", root/"kpi_late.csv"
            # A has a gap. B's untouched two-slot incident should be removed.
            write_csv(source,[row(1,0,100), row(2,0,80,0,"B-1"), row(3,1,150,0),
                              row(4,1,90,0,"B-1"), row(5,3,175,0), row(6,40,210)])
            cache = root/"work"
            original = build(root,cache,2,False,BASE)
            output(original,root/"output")
            baseline = root/"output/report.json"
            self.assertEqual(original["summary"]["unplanned"],1)
            self.assertEqual(original["summary"]["traffic_bytes"],120)
            write_csv(late,[row(99,2,180,0), row(98,2,99), row(100,3,15,0), row(2,1,501)])
            files = [baseline,*sorted(cache.glob("*.sqlite"))]
            def hashes():
                return [sha256(p.read_bytes()).digest() for p in files]
            before = hashes()
            old_open = Path.open

            def no_feed(path, *args, **kwargs):
                if path == source:
                    raise AssertionError("The late path reopened the original feed")
                return old_open(path,*args,**kwargs)

            args = (root,cache,baseline,late,BASE)
            with patch.object(Path,"open",no_feed):
                fast,_ = apply_change(*args)
                result, report = apply_change(*args,full=True)
            self.assertEqual(fast,result)
            self.assertEqual(before,hashes())
            self.assertEqual([result[k] for k in ("filled","replaced","ignored")],[1,1,2])
            # A deltas are 0, 50, 30, 15 after reset, then 195. B contributes 10.
            self.assertEqual(result["traffic_bytes"],300)
            self.assertEqual(result["A7"],1)
            self.assertEqual(report["incidents"][0]["site_id"],"A")
            self.assertEqual(report["incidents"][0]["minutes"],15)
            self.assertEqual(report["rules"]["min_down_slots"],3)
            self.assertEqual(api(report,"/api/summary")[1]["handover_ref"],"NOC-2561")
            self.assertEqual(report["cells"][1]["states"][:2],"dd")
            readme = root/"README.md"
            readme.write_text("receipt\n# Night shift handover\n\nLocal benchmark\n")
            write_note(readme,result)
            saved = readme.read_bytes()
            write_note(readme,result)
            self.assertEqual(readme.read_bytes(),saved)
            self.assertTrue(saved.startswith(b"receipt"))
            self.assertIn(b"Local benchmark",saved)

    def test_empty_batch_still_changes_threshold(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root/"cells.csv").write_text(
                "cell_id,site_id,cluster,vendor,band_mhz,status,decommissioned_at\n"
                "A-1,A,X,ALPHA,700,active,\n")
            (root/"maintenance.csv").write_text("ticket,site_id,activity,start_ist,end_ist\n")
            write_csv(root/"kpi_5min.csv",[row(1,0,20,0),row(2,1,20,0)])
            write_csv(root/"kpi_late.csv",[])
            cache = root/"work"
            original = build(root,cache,1,False,BASE)
            output(original,root/"output")
            result,_ = apply_change(root,cache,root/"output/report.json",root/"kpi_late.csv",BASE)
            self.assertEqual(original["summary"]["unplanned"],1)
            self.assertEqual(result["A7"],0)
            self.assertEqual(result["traffic_bytes"],0)


if __name__ == "__main__":
    unittest.main()
