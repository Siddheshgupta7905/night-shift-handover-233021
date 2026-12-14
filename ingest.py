"""Bounded input fan-out, event-time deduplication and a replayable disk cache."""
import csv
import json
import multiprocessing as mp
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

START = datetime(2026, 12, 7, tzinfo=timezone.utc)
STEP = timedelta(minutes=5)
SLOTS = 576
DAY = 288
LATE = 24
BATCH = 512
FIELDS = "ingest_seq,ts,cell_id,dl_bytes_total,prb_util,rrc_conn,drop_calls,call_attempts,avail_sec"
SCHEMA = """
CREATE TABLE clean (
  cell_id TEXT, slot INTEGER, ingest_seq INTEGER, dl_bytes_total INTEGER,
  prb_util TEXT, rrc_conn INTEGER, drop_calls INTEGER, call_attempts INTEGER,
  avail_sec INTEGER, PRIMARY KEY (cell_id, slot)
) WITHOUT ROWID
"""


@lru_cache(maxsize=SLOTS + 1)
def interval(ts):
    delta = datetime.fromisoformat(ts.replace("Z", "+00:00")) - START
    if delta % STEP:
        raise ValueError(f"Unaligned timestamp {ts}")
    return delta // STEP


def instant(i):
    return START + STEP * i


def stamp(i):
    return instant(i).isoformat().replace("+00:00", "Z")


def read_inventory(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {row["cell_id"]: row for row in csv.DictReader(f)}


def canonical(rows):
    """The boundary at high - 24 is inclusive. Emit only older slots."""
    waiting = {}
    high = -1
    cursor = 0
    for row in rows:
        seq, ts, cid, counter, prb, users, drops, calls, avail = row
        t = interval(ts)
        if not 0 <= t < SLOTS:
            raise ValueError(f"Interval outside the stated feed: {ts}")
        if t < high - LATE:
            raise ValueError(f"Delay beyond 120 minutes at ingest_seq {seq}")
        if t > high:
            high = t
            while cursor < high - LATE:
                yield from waiting.pop(cursor, {}).values()
                cursor += 1
        bucket = waiting.setdefault(t, {})
        seq = int(seq)
        if cid not in bucket or seq > bucket[cid][2]:
            bucket[cid] = (cid, t, seq, int(counter), prb, int(users),
                           int(drops), int(calls), int(avail))
    for t in sorted(waiting):
        yield from waiting[t].values()


def incoming(reader):
    while True:
        batch = reader.recv()
        if batch is None:
            return
        yield from batch


def ingest_worker(reader, path):
    # Each process is the sole writer for its sites. Only winners reach disk.
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA cache_size=-2048")
        db.execute("DROP TABLE IF EXISTS clean")
        db.execute(SCHEMA)
        with db:
            db.executemany("INSERT INTO clean VALUES(?,?,?,?,?,?,?,?,?)",
                           canonical(incoming(reader)))
    finally:
        reader.close()
        db.close()


def route(source, owners, files):
    ctx = mp.get_context("spawn")
    writers, processes = [], []
    batches = [[] for _ in files]
    total = 0
    try:
        for path in files:
            reader, writer = ctx.Pipe(duplex=False)
            p = ctx.Process(target=ingest_worker, args=(reader, path))
            p.start()
            reader.close()
            writers.append(writer)
            processes.append(p)
        with source.open(encoding="utf-8-sig", newline="") as f:
            rows = csv.reader(f)
            if next(rows) != FIELDS.split(","):
                raise ValueError("Unexpected KPI column order")
            for row in rows:
                k = owners[row[2]]
                batches[k].append(row)
                total += 1
                if len(batches[k]) >= BATCH:
                    writers[k].send(batches[k])  # OS pipe blocks a fast producer
                    batches[k] = []
        for sender, batch in zip(writers, batches):
            if batch:
                sender.send(batch)
            sender.send(None)
    finally:
        for sender in writers:
            sender.close()
        for p in processes:
            p.join()
    if any(p.exitcode != 0 for p in processes):
        raise RuntimeError("An ingestion worker failed. No cache was marked complete.")
    return total


def prepare(data, cache, inventory, workers, reuse):
    if workers < 1 or workers > 32:
        raise ValueError("Select 1 to 32 workers")
    cache.mkdir(exist_ok=True, parents=True)
    sites = sorted({c["site_id"] for c in inventory.values()})
    parts = {site: i % workers for i, site in enumerate(sites)}
    owners = {cid: parts[c["site_id"]] for cid, c in inventory.items()}
    files = [cache / f"part-{n}.sqlite" for n in range(workers)]
    marker = cache / "manifest.json"
    source = data / "kpi_5min.csv"
    identity = {"version": 1, "source": str(source.resolve()),
                "size": source.stat().st_size, "mtime_ns": source.stat().st_mtime_ns,
                "owners": owners, "workers": workers}
    if reuse:
        if not marker.exists() or not all(path.is_file() for path in files):
            raise ValueError("Run once without --reuse to build the clean cache")
        previous = json.loads(marker.read_text())
        if previous["identity"] != identity:
            raise ValueError("Feed, partitions or worker count changed. Run without --reuse.")
        total = previous["rows"]
    else:
        marker.unlink(missing_ok=True)
        total = route(source, owners, files)
        marker.write_text(json.dumps({"identity": identity, "rows": total}))
    groups = [{c: inventory[c] for c in owners if owners[c] == n} for n in range(workers)]
    return list(zip(files, groups)), total
