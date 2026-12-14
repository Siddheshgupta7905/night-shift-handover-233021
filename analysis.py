"""Read one canonical cell at a time, then merge runs by site."""
import csv
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from itertools import groupby

from ingest import DAY, SLOTS, instant, interval, stamp
from rules import gb, two_places

IST = timezone(timedelta(hours=5, minutes=30))
REF = "NOC-2561"


def load_windows(path):
    def utc(s):
        return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=IST).astimezone(timezone.utc)
    windows = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as f:
        for w in csv.DictReader(f):
            windows[w["site_id"]].append((utc(w["start_ist"]), utc(w["end_ist"]),
                                          w["ticket"], w["activity"]))
    return windows


def runs(flags):
    """Return half-open runs [start,end). False includes absent intervals."""
    i = 0
    for flag, group in groupby(flags):
        n = sum(1 for _ in group)
        if flag:
            yield i, i + n
        i += n


def incidents_for(runs_by_site, windows, rules):
    merged = []
    for site, start, end, cid in sorted(runs_by_site):
        if end - start < rules.min_down_slots:
            continue
        if (merged and merged[-1]["site_id"] == site and
                rules.overlaps(start, merged[-1]["end"])):
            incident = merged[-1]
            incident["end"] = max(incident["end"], end)
        else:
            incident = {"site_id": site, "start": start, "end": end, "runs": []}
            merged.append(incident)
        incident["runs"].append({"cell_id": cid, "start": start, "end": end})
    for inc in merged:
        a, b = inc["start"], inc["end"]
        match = next((w for w in windows.get(inc["site_id"], [])
                      if rules.covers(instant(a), instant(b), w)), None)
        inc.update(start_utc=stamp(a), end_utc=stamp(b), minutes=5*(b-a),
                   planned=bool(match), ticket=match[2] if match else None,
                   activity=match[3] if match else None,
                   cells=sorted({r["cell_id"] for r in inc["runs"]}))
    return sorted(merged, key=lambda x: (x["start"], x["site_id"]))


def sleeping(cid, states, traffic, users, avail, rules):
    def silent(t):
        return (t >= DAY and states[t] == "o" and avail[t] == 300 and
                traffic[t] == 0 and users[t] == 0 and traffic[t-1] is not None)
    for a, b in runs(silent(t) for t in range(SLOTS)):
        if b - a < rules.sleep_min_slots:
            continue
        old = traffic[a-DAY:b-DAY]
        old_users = users[a-DAY:b-DAY]
        # Missing baseline slots do not count as evidence of activity.
        active = sum(v is not None and v > 0 for v in old)
        connections = sum(v or 0 for v in old_users)
        if not rules.normally_busy(b-a, active, connections):
            continue
        volume = sum(v or 0 for v in old)
        yield dict(cell_id=cid, start=a, end=b, start_utc=stamp(a), end_utc=stamp(b),
                   minutes=5*(b-a), slots=b-a, baseline_active=active,
                   baseline_bytes=volume, baseline_gb=gb(volume),
                   baseline_users=round(connections/(b-a), 1), users=0,
                   available_pct=100, traffic_bytes=0,
                   before=traffic[:DAY], after=traffic[DAY:])


def analyze_part(args):
    path, inventory, rules = args
    db = sqlite3.connect(path)
    db.execute("PRAGMA cache_size=-2048")
    counts, prb_sum = Counter(), Decimal(0)
    vendor_max = {}
    total = [0]*SLOTS
    cell_map, outages, suspects = [], [], []
    try:
        for cid, meta in sorted(inventory.items()):
            cutoff = interval(meta["decommissioned_at"]) if meta["decommissioned_at"] else SLOTS
            states = ["." if i < cutoff else "x" for i in range(SLOTS)]
            traffic, users, avail = [None]*SLOTS, [None]*SLOTS, [None]*SLOTS
            previous = None
            rows = db.execute("""SELECT slot,dl_bytes_total,prb_util,rrc_conn,avail_sec
                                 FROM clean WHERE cell_id=? ORDER BY slot""", (cid,))
            for t, current, raw, rrc, available in rows:
                counts["clean"] += 1
                if previous is None:
                    counts["first"] += 1
                elif current < previous:
                    counts["resets"] += 1
                traffic[t] = rules.volume(previous, current, meta, t)
                total[t] += traffic[t]
                previous = current
                users[t], avail[t] = rrc, available
                states[t] = "d" if rules.down(available) else "o"
                vendor = meta["vendor"]
                prb = rules.prb(raw, vendor)
                if prb is not None:
                    counts["prb_n"] += 1
                    prb_sum += prb
                    vendor_max[vendor] = max(vendor_max.get(vendor, 0), float(raw))
            counts["missing"] += states.count(".")
            counts["retired_slots"] += states.count("x")
            counts["down_slots"] += states.count("d")
            for a, b in runs(ch == "d" for ch in states):
                outages.append((meta["site_id"], a, b, cid))
            for finding in sleeping(cid, states, traffic, users, avail, rules):
                suspects.append(finding)
                for t in range(finding["start"], finding["end"]):
                    states[t] = "s"
            cell_map.append(dict(**meta, states="".join(states),
                                 traffic_bytes=sum(v or 0 for v in traffic)))
    finally:
        db.close()
    return counts, prb_sum, vendor_max, total, cell_map, outages, suspects


def assemble(parts, raw, windows, rules):
    counts, prb_sum, maxima = Counter(), Decimal(0), {}
    traffic = [0]*SLOTS
    cells, outages, suspects = [], [], []
    for c, p, maximum, volumes, group, down, sleep in parts:
        counts.update(c)
        prb_sum += p
        for vendor, top in maximum.items():
            maxima[vendor] = max(maxima.get(vendor, 0), top)
        traffic = [x+y for x, y in zip(traffic, volumes)]
        cells.extend(group)
        outages.extend(down)
        suspects.extend(sleep)
    incidents = incidents_for(outages, windows, rules)
    by_id = {c["cell_id"]: c for c in cells}
    for inc in incidents:
        for r in inc["runs"]:
            cell = by_id[r["cell_id"]]
            a, b = r["start"], r["end"]
            color = "p" if inc["planned"] else "u"
            cell["states"] = cell["states"][:a] + color*(b-a) + cell["states"][b:]
    suspects.sort(key=lambda x: (x["cell_id"], x["start"]))
    ids = sorted({s["cell_id"] for s in suspects})
    planned = sum(inc["planned"] for inc in incidents)
    mean = two_places(prb_sum/counts["prb_n"]) if counts["prb_n"] else None
    summary = dict(raw_rows=raw, clean_readings=counts["clean"], duplicates=raw-counts["clean"],
                   traffic_bytes=sum(traffic), traffic_gb=gb(sum(traffic)),
                   first_readings=counts["first"], counter_resets=counts["resets"],
                   day_gb=[gb(sum(traffic[:DAY])), gb(sum(traffic[DAY:]))],
                   mean_prb_pct=mean, valid_prb=counts["prb_n"],
                   missing_prb=counts["clean"]-counts["prb_n"], vendor_raw_max=maxima,
                   planned=planned, unplanned=len(incidents)-planned, incidents=len(incidents),
                   sleeping_cells=ids, down_slots=counts["down_slots"],
                   missing_slots=counts["missing"], retired_slots=counts["retired_slots"],
                   cells=len(cells), sites=len({c["site_id"] for c in cells}),
                   decommissioned=sum(bool(c["decommissioned_at"]) for c in cells))
    assert counts["clean"] + counts["missing"] + counts["retired_slots"] == len(cells)*SLOTS
    assert sum(c["traffic_bytes"] for c in cells) == sum(traffic)
    return dict(handover_ref=REF, start_utc=stamp(0), end_utc=stamp(SLOTS), step_minutes=5,
                rules=vars(rules), summary=summary, traffic_bytes=traffic, incidents=incidents,
                sleepers=suspects, cells=sorted(cells, key=lambda x:x["cell_id"]))
