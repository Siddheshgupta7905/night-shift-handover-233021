DGP1.eyJ2IjoxLCJyIjoiMjMzMDIxIiwibiI6IlNpZGRoZXNoIEd1cHRhIiwicyI6MTc5NzIyNzEzMjIwNywiYSI6eyJhMSI6IjI3MjE0MCIsImEyIjoiNjk0NzcuNzciLCJhMyI6IjIzIiwiYTQiOiI0Mi4wOSIsImE1IjoiTUgxMTEzLTEsTUgyNzIyLTIsTUg5MDczLTEsTUg5NDcwLTMiLCJhNiI6IjY5NDc4LjUwIiwiYTciOiIyMCJ9LCJ0Ijp7ImExIjpbNTc4NDI0Niw1Nzg0MjQ2XSwiYTIiOls1Nzk3Nzk1LDU3OTc3OTVdLCJhMyI6WzU4MDc3MjksNTgwNzkyOV0sImE0IjpbNTgxNTkxMCw1ODE1OTEwXSwiYTUiOls1ODI0MTEwLDU4MjQxMTBdLCJhNiI6WzU4MzUwMzAsNTgzNTAzMF0sImE3IjpbNTg0MjU0MSw1ODQyNTQxXX0sImNyIjo1MDczMjkyLCJnIjo1ODQ5ODY5fQ.z86pl6

# Night shift handover

**Siddhesh Gupta** · 233021 · NOC-2561

The revised report for 7–8 December 2026 shows **69,478.50 GB** of downlink traffic, **20 unplanned incidents** and **6 planned incidents** across 160 sites.

- **Longest unplanned outage.** The 75-minute incident at `MH9363` affected all three sectors between 09:15 and 10:30 UTC on 8 December.
- **Follow-up for the next shift.** Four cells reported full availability while carrying no traffic for 3½ to 5 hours. Start with `MH9470-3`, which carried 41.75 GB during the same window a day earlier.

## Results

The 48-hour feed covers 480 cells, each with 576 five-minute slots. All times below are UTC. The end time marks the first slot outside each window.

| Metric | Original feed | After the change |
| --- | ---: | ---: |
| Clean readings | **A1** · 272,140 | 272,209 |
| Downlink traffic (GB) | **A2** · 69,477.77 | **A6** · 69,478.50 |
| Unplanned site incidents | **A3** · 23 | **A7** · 20 |
| Planned site incidents | 6 | 6 |
| Mean PRB utilisation | **A4** · 42.09% | 42.09% |
| Consecutive down slots required per cell | 2 (10 minutes) | 3 (15 minutes) |

**A5 · Sleeping-cell suspects**

`MH1113-1,MH2722-2,MH9073-1,MH9470-3`

The same four cells appear in both reports. [Compare their traffic across the two days](#sleeping-cell-evidence).

## How to run

Use **Python 3.10 or newer** with the standard library. Run all commands from the folder containing [app.py](app.py).

Create a `data/` folder and copy in the assessment files. The public repository excludes CSV files, the SQLite cache and generated reports.

| File | Purpose |
| --- | --- |
| `data/kpi_5min.csv` | Original readings in arrival order |
| `data/cells.csv` | Site, sector, vendor and decommissioning details |
| `data/maintenance.csv` | Approved maintenance windows in IST |
| `data/kpi_late.csv` | Extra readings for the change request only |

### Build both reports

```sh
python app.py --workers 4
python change.py --full
```

1. The first command prints A1–A5, caches clean readings in `work/` and creates `output/console.html`.
2. The second prints A6 and A7, checks them against a replay of the cache and creates `changed/console.html`. Use `python change.py` for just the revised answers.

Open either HTML file directly to inspect the report offline. Keep the original `work/` and `output/` folders together for subsequent corrections.

### Run the dashboard and API

Choose one command at a time. Both serve the dashboard at [127.0.0.1:8000](http://127.0.0.1:8000/). Press **Ctrl+C** to stop the server before switching versions.

| Version | Command |
| --- | --- |
| Original | `python app.py --workers 4 --reuse --serve --open` |
| Revised | `python change.py --serve --open` |

On Windows, `Run.bat` builds and opens the original version. Use `py -3` in place of `python` if needed. On macOS or Linux, use `python3` if that is the installed command.

<!-- change-start -->

## Change request

When the collector came back online, it delivered **92 late readings** for **29 cells**. Of those, 69 filled gaps and 23 replaced older readings. The pipeline kept the highest `ingest_seq` for each cell and interval, even when a correction arrived more than two hours late.

**Traffic increased by 732,389,946 bytes.** At `MH8210-1`, the original feed jumped from 05:35 to 06:45 UTC on 8 December. The counter restarted during that gap. The late readings revealed 122,395,858 bytes of previously uncounted traffic before that restart.

**Unplanned incidents fell from 23 to 20.** Four ten-minute incidents at `MH5317`, `MH5871`, `MH3108` and `MH6146` fell below the new three-slot threshold. The late batch revealed one additional 35-minute incident at `MH8210` from 05:55 to 06:30 UTC. The six planned incidents stayed the same.

A corrected counter also changes the starting point for the next traffic calculation. [change.py](change.py) therefore recalculates the histories of the 29 affected cells using indexed SQLite reads. It reuses the other cells’ outage runs, applies the new threshold and merges overlaps by site. Neither mode rereads `kpi_5min.csv`.

<!-- change-end -->

## What I found wrong in the data dictionary

The dictionary swaps the PRB units for BRAVO and CHARLIE. **CHARLIE sends ratios. ALPHA and BRAVO send percentages.** In the original clean feed, 96,451 BRAVO values exceeded 1, while every CHARLIE value was at most 0.995.

| Vendor | Nonempty readings | Highest raw PRB | Conversion to percent |
| --- | ---: | ---: | --- |
| ALPHA | 122,116 | 99.5 | Keep the raw value |
| BRAVO | 96,562 | 99.5 | Keep the raw value |
| CHARLIE | 52,181 | 0.995 | Multiply by 100 |

I used the vendor to choose the conversion because a valid percentage can also be below 1. The original mean of **42.09%** includes zeroes and gives equal weight to 270,859 readings. It excludes 1,281 blanks.

## How the pipeline works

1. **Stream and deduplicate.** [ingest.py](ingest.py) reads one row at a time and assigns all sectors of a site to the same worker. Each worker keeps up to 25 five-minute slots open, including the exact two-hour boundary. It writes the highest-sequence reading for each cell and slot to its own SQLite file. This removed 5,433 duplicates from 277,573 arrivals.
2. **Calculate traffic.** [rules.py](rules.py) subtracts the previous observed counter from the current one, even across gaps. The first reading contributes zero. A lower counter signals a restart, so the current value counts as traffic. The original feed contained 77 resets. The pipeline sums integer bytes and divides by 1,000,000,000 to get GB.
3. **Group incidents.** [analysis.py](analysis.py) counts a slot as down only when `avail_sec == 0`. A missing or partially available slot breaks the run. Each cell must meet the duration threshold before overlapping runs at the same site merge. Runs that only touch at an endpoint stay separate.
4. **Classify maintenance.** The pipeline converts IST windows to UTC by subtracting 5 hours 30 minutes. One approved window for the site must cover the entire merged incident for it to count as planned.

Of the **276,480** possible slots in the original feed, 272,140 had a reading and 2,033 were missing. Seven decommissioned cells account for the remaining 2,307 slots of expected silence.

## Sleeping-cell evidence

A quiet cell can look the same as a sleeping one. I used two checks to distinguish them.

- **Day 2 silence.** The cell reports 300 seconds of availability, zero traffic and zero connected users for at least 12 consecutive slots (one hour). Each slot needs a reading immediately before it to confirm the zero delta.
- **Day 1 demand.** In the same time window, at least 80% of slots carry traffic and the cell averages at least five connected users. All four suspects carried traffic in every matching slot on day 1.

| Cell | 8 Dec window (UTC) | Silent minutes | Day 1 traffic | Day 1 mean users | Day 2 traffic |
| --- | --- | ---: | ---: | ---: | ---: |
| `MH1113-1` | 06:30–11:30 | 300 | 10.47 GB | 25.5 | 0 GB |
| `MH2722-2` | 05:30–09:00 | 210 | 33.25 GB | 82.0 | 0 GB |
| `MH9073-1` | 04:50–09:30 | 280 | 26.83 GB | 53.0 | 0 GB |
| `MH9470-3` | 10:50–14:35 | 225 | 41.75 GB | 105.8 | 0 GB |

## Inspect the results

Select a site in **Incidents** to see its sector timelines and any matching maintenance ticket. **Cell map** shows all 480 cells over time. **Sleeping cells** overlays the two days of traffic. Switching between UTC and IST changes the displayed times while keeping the comparison windows aligned.

Each full report includes `console.html`, `report.json`, `incidents.csv` and `sleepers.csv`. The revised run also writes `changed/answers.json`.

| GET endpoint | Response |
| --- | --- |
| `/api/summary` | Network totals and data quality counts |
| `/api/incidents` | Site incidents, affected cells and maintenance tickets |
| `/api/cells` | Cell metadata and five-minute state history |
| `/api/sleepers` | Suspect windows and traffic on both days |
| `/api/traffic_bytes` | Network traffic in bytes for each of the 576 slots |
| `/api/report` | Complete report used by the dashboard |

All JSON responses, including unknown-route errors, carry the top-level field `"handover_ref": "NOC-2561"`.

## Tests and performance

```sh
python -m unittest discover -s tests -v
python benchmark.py
```

The 13 tests in [tests/](tests/) cover duplicate selection, the two-hour boundary, counter resets, missing intervals, maintenance windows, overlapping outages, sleeping cells, late corrections and API responses.

### Rows per second with 1 worker vs. 4 workers

<!-- benchmark-start -->

On Windows AMD64 with Python 3.13.1, four workers processed **3.82×** as many rows per second as one worker. All six runs produced identical reports.

| Workers per stage | Median elapsed time | Input rows per second |
| ---: | ---: | ---: |
| 1 | 8.3248 s | 33,343 |
| 4 | 2.1765 s | 127,531 |

Each configuration ran three times in alternating order. Throughput is 277,573 original arrivals divided by the unrounded median time. The timer includes worker startup, input reads, a fresh SQLite cache, analysis and report generation. It excludes server startup, result comparison and cleanup.

<!-- benchmark-end -->

Run `python benchmark.py --write` to replace the measurements above with results from your machine.

## What I cut

- **Continuous collection and alerts.** The pipeline finishes when the file ends. It does not resume an interrupted stream or send live notifications.
- **A geographic map.** The inventory has no coordinates, so the console shows each cell against time.
- **A longer traffic baseline.** The feed supplies only one comparison day. The detector can miss short failures or flag a one-off change in demand. The four suspects need investigation before assigning a cause.
