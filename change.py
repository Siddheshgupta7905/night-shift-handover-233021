"""Apply the offline collector batch against the original cache, without changing it."""
import argparse
import csv
import json
import multiprocessing as mp
import sqlite3
import webbrowser
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from dataclasses import replace
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from analysis import REF, analyze_part, assemble, incidents_for, load_windows
from app import ROOT, handler_for, output
from ingest import FIELDS, SCHEMA, SLOTS, interval, prepare, read_inventory
from rules import Rules, gb


def merge_late(batch, groups, patch):
    """Reduce late arrivals by R1, then copy only winning cells into a scratch shard."""
    owner = {cid: path for path, group in groups for cid in group}
    arrived = filled = replaced = 0
    dirty = set()
    with closing(sqlite3.connect(patch)) as db, db:
        db.execute(SCHEMA)
        db.execute(SCHEMA.replace("TABLE clean", "TABLE late"))
        with batch.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            if next(reader, None) != FIELDS.split(","):
                raise ValueError("Unexpected late file header")
            for seq, ts, cid, counter, prb, users, drops, calls, avail in reader:
                t = interval(ts)
                if cid not in owner or not 0 <= t < SLOTS:
                    raise ValueError(f"Unknown cell or invalid slot: {cid} {ts}")
                arrived += 1
                db.execute("""INSERT INTO late VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(cell_id,slot) DO UPDATE SET
                      ingest_seq=excluded.ingest_seq, dl_bytes_total=excluded.dl_bytes_total,
                      prb_util=excluded.prb_util, rrc_conn=excluded.rrc_conn,
                      drop_calls=excluded.drop_calls, call_attempts=excluded.call_attempts,
                      avail_sec=excluded.avail_sec
                    WHERE excluded.ingest_seq > late.ingest_seq""",
                    (cid,t,int(seq),int(counter),prb,int(users),int(drops),int(calls),int(avail)))

        # The original shards have an index on (cell_id, slot). Use key lookups only.
        candidates = {r[0] for r in db.execute("SELECT DISTINCT cell_id FROM late")}
        for path, group in groups:
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as src:
                for cid in sorted(candidates.intersection(group)):
                    for row in db.execute("SELECT * FROM late WHERE cell_id=?", (cid,)):
                        old = src.execute("SELECT ingest_seq FROM clean WHERE cell_id=? AND slot=?",
                                          row[:2]).fetchone()
                        if old and old[0] >= row[2]:
                            continue
                        if cid not in dirty:
                            history = src.execute("SELECT * FROM clean WHERE cell_id=?", (cid,))
                            db.executemany("INSERT INTO clean VALUES(?,?,?,?,?,?,?,?,?)", history)
                            dirty.add(cid)
                        db.execute("INSERT OR REPLACE INTO clean VALUES(?,?,?,?,?,?,?,?,?)", row)
                        if old:
                            replaced += 1
                        else:
                            filled += 1
    return dirty, dict(arrivals=arrived, filled=filled, replaced=replaced,
                       ignored=arrived-filled-replaced, affected_cells=len(dirty))


def apply_change(data, cache, baseline, batch, rules, full=False):
    settings = replace(rules, min_down_slots=3)
    inventory = read_inventory(data / "cells.csv")
    windows = load_windows(data / "maintenance.csv")
    manifest = json.loads((cache / "manifest.json").read_text(encoding="utf-8"))
    workers = manifest["identity"]["workers"]
    # reuse=True checks metadata and never streams kpi_5min.csv again.
    groups, raw = prepare(data, cache, inventory, workers, True)
    prior = json.loads(baseline.read_text(encoding="utf-8"))
    if (prior["handover_ref"] != REF or prior["rules"] != vars(rules)
            or prior["summary"]["raw_rows"] != raw or rules.min_down_slots > 3
            or {c["cell_id"] for c in prior["cells"]} != set(inventory)):
        raise ValueError("The saved baseline does not match the cache and original rules.")

    with TemporaryDirectory() as tmp:
        patch = Path(tmp) / "affected.sqlite"
        dirty, stats = merge_late(batch, groups, patch)
        affected = {c: inventory[c] for c in dirty}
        updated = analyze_part((patch, affected, settings))

    # Recompute whole affected histories, including deltas on the following real readings.
    old_traffic = sum(c["traffic_bytes"] for c in prior["cells"] if c["cell_id"] in dirty)
    total = prior["summary"]["traffic_bytes"] - old_traffic + sum(updated[3])

    # Raising the threshold cannot turn an old one-slot run into a qualifying run.
    # Reuse unaffected per-cell runs, then re-filter and merge all sites from scratch.
    down = [(event["site_id"], run["start"], run["end"], run["cell_id"])
            for event in prior["incidents"] for run in event["runs"] if run["cell_id"] not in dirty]
    events = incidents_for(down + updated[5], windows, settings)
    unplanned = sum(not event["planned"] for event in events)
    result = dict(handover_ref=REF, **stats, traffic_bytes=total, A6=gb(total), A7=unplanned,
                  planned=len(events)-unplanned, incidents=len(events),
                  clean_readings=prior["summary"]["clean_readings"] + stats["filled"],
                  min_down_slots=settings.min_down_slots)

    report = None
    if full:
        # Optional console rebuild uses cached winners for other metrics such as exact PRB.
        remaining = [(path, {c:m for c,m in group.items() if c not in dirty}, settings)
                     for path, group in groups]
        with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as pool:
            report = assemble([updated, *pool.map(analyze_part, remaining)],
                              raw+stats["arrivals"], windows, settings)
        summary = report["summary"]
        if (summary["traffic_bytes"] != total or summary["unplanned"] != unplanned or
                summary["clean_readings"] != result["clean_readings"] or report["incidents"] != events):
            raise RuntimeError("The cached replay disagrees with the incremental calculation")
        report["change"] = result
    return result, report


def write_note(path, result):
    start, end = "<!-- change-start -->", "<!-- change-end -->"
    text = path.read_text(encoding="utf-8")
    section = f"""{start}
## Change request

Place the extra file in `data/kpi_late.csv`. After the original four-worker build,
run `python change.py` for the two revised answers. Use `python change.py --open`
for the revised offline console or `python change.py --serve` for the updated API.
The revised exports go to `changed/`. The original cache and output remain intact.

The offline batch bypasses the normal two-hour limit. The highest numeric ingest
sequence wins within the batch and against the original reading. Of {result['arrivals']} arrivals,
{result['filled']} filled gaps, {result['replaced']} replaced readings and {result['ignored']} lost the sequence comparison.
The revised grid contains {result['clean_readings']:,} readings.

The fast path recomputes {result['affected_cells']} affected cell histories from indexed SQLite reads.
This also corrects the delta at the next observation. Unaffected cell runs come
from the baseline report. A run now needs at least three consecutive down slots
before overlapping runs merge by site. The merged interval must fit in one
approved maintenance window. The optional console also replays unchanged
cached winners for all other metrics and verifies the incremental totals.
Neither path reads the raw KPI feed again.

| Answer | Result |
| --- | ---: |
| A6 · Revised traffic in GB | {result['A6']} |
| A7 · Revised unplanned incidents | {result['A7']} |

The revised total is {result['traffic_bytes']:,} bytes across the network.
There are {result['incidents']} incidents, including {result['planned']} planned.
{end}"""
    if start in text or end in text:
        if text.count(start) != 1 or text.count(end) != 1 or text.index(start) > text.index(end):
            raise ValueError("Check the change markers in README.md")
        text = text.split(start)[0] + section + text.split(end)[1]
    else:
        text = text.rstrip() + "\n\n" + section + "\n"
    path.write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--late", type=Path, default=ROOT / "data/kpi_late.csv")
    parser.add_argument("--write", action="store_true", help="Update only the README change section")
    parser.add_argument("--full", action="store_true", help="Also generate the revised console and exports")
    parser.add_argument("--open", action="store_true", help="Open the revised console")
    parser.add_argument("--serve", action="store_true", help="Serve the revised report and API")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    baseline = ROOT / "output/report.json"
    if not args.late.is_file():
        parser.error(f"Missing late batch: {args.late}")
    if not baseline.is_file() or not (ROOT / "work/manifest.json").is_file():
        parser.error("No baseline found. Run python app.py --workers 4 once, then repeat.")
    result, report = apply_change(ROOT/"data", ROOT/"work", baseline, args.late,
                                  Rules.read(ROOT/"rules.json"), args.full or args.open or args.serve)
    out = ROOT / "changed"
    out.mkdir(exist_ok=True)
    (out/"answers.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(f"Late rows {result['arrivals']} | gaps filled {result['filled']} | replacements "
          f"{result['replaced']} | ignored {result['ignored']} | affected cells {result['affected_cells']}")
    print(f"A6 {result['A6']}\nA7 {result['A7']}", flush=True)
    if args.write:
        write_note(ROOT/"README.md", result)
        print("Updated the change section of README.md")
    if report is not None:
        output(report, out)
        print("Cached replay verified. Revised console: changed/console.html")
    if args.serve:
        with ThreadingHTTPServer(("127.0.0.1",args.port), handler_for(report)) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"Revised console: {url} (Ctrl+C to stop)",flush=True)
            if args.open:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    elif args.open:
        webbrowser.open((out/"console.html").resolve().as_uri())


if __name__ == "__main__":
    mp.freeze_support()
    main()
