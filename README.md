DGP1.eyJ2IjoxLCJyIjoiMjMzMDIxIiwibiI6IlNpZGRoZXNoIEd1cHRhIiwicyI6MTc5NzIyNzEzMjIwNywiYSI6eyJhMSI6IjI3MjE0MCIsImEyIjoiNjk0NzcuNzciLCJhMyI6IjIzIiwiYTQiOiI0Mi4wOSIsImE1IjoiTUgxMTEzLTEsTUgyNzIyLTIsTUg5MDczLTEsTUg5NDcwLTMiLCJhNiI6IjY5NDc4LjUwIiwiYTciOiIyMCJ9LCJ0Ijp7ImExIjpbNTc4NDI0Niw1Nzg0MjQ2XSwiYTIiOls1Nzk3Nzk1LDU3OTc3OTVdLCJhMyI6WzU4MDc3MjksNTgwNzkyOV0sImE0IjpbNTgxNTkxMCw1ODE1OTEwXSwiYTUiOls1ODI0MTEwLDU4MjQxMTBdLCJhNiI6WzU4MzUwMzAsNTgzNTAzMF0sImE3IjpbNTg0MjU0MSw1ODQyNTQxXX0sImNyIjo1MDczMjkyLCJnIjo1ODQ5ODY5fQ.z86pl6

# Night shift handover

Siddhesh Gupta · 233021 · NOC-2561

The network carried **69,477.77 GB** in 48 hours. Of 29 site incidents, **23 were unplanned** and six fell inside approved windows. The longest unplanned incident affected all three sectors of MH9363 on 8 December from 09:15 to 10:30 UTC. Four cells reported full availability but served no users for several hours.

## How to run

Use Python 3.10 or newer. All dependencies are in the Python standard library.

1. Clone or download the repository, then open the folder containing `app.py`.
2. Create a `data` folder in that directory. Copy the three files supplied by the assessment into it as `data/kpi_5min.csv`, `data/cells.csv` and `data/maintenance.csv`. The public repository excludes every CSV, the working database and generated reports.
3. From the project directory run the commands below. On Windows, use `py -3` in place of `python` if needed. On Linux or macOS, `python3` also works.

```sh
python -m unittest discover -s tests -v
python app.py --workers 4
python app.py --workers 4 --reuse --serve --open
```

The first app command prints the answers and creates `output/console.html`. Open it directly for offline use. The second command reuses the clean rows and serves the console and API at http://127.0.0.1:8000/. Stop the server with Ctrl+C. Use `--port 8080` if necessary. On Windows, double-clicking `Run.bat` performs a fresh build and opens the console.

To use a different input directory, specify `--data` followed by its path. To try a single worker, run `python app.py --workers 1`. Changing the worker count requires a fresh build.

## Original feed results

| Answer | Result |
| --- | --- |
| A1 · Clean readings | 272140 |
| A2 · Downlink GB | 69477.77 |
| A3 · Unplanned site incidents | 23 |
| A4 · Mean PRB (%) | 42.09 |
| A5 · Sleeping-cell suspects | MH1113-1,MH2722-2,MH9073-1,MH9470-3 |

The feed covers 7 December 2026 00:00 UTC through 9 December 2026 00:00 UTC, excluding the end. All time ranges use an exclusive end. The two days carried 35,028.59 GB and 34,449.18 GB, respectively.

## What I found wrong in the data dictionary

**CHARLIE sends the PRB ratio. ALPHA and BRAVO send percentages.** The dictionary swaps BRAVO and CHARLIE. After deduplication, BRAVO had 96,451 readings above 1. No CHARLIE reading exceeded 1.

| Vendor | Nonempty PRB values | Raw maximum | Conversion |
| --- | ---: | ---: | --- |
| ALPHA | 122,116 | 99.5 | Keep as percentage |
| BRAVO | 96,562 | 99.5 | Keep as percentage |
| CHARLIE | 52,181 | 0.995 | Multiply by 100 |

The mean uses all 270,859 nonempty values with equal weight. It includes genuine zeroes and excludes 1,281 blanks. The unrounded result is about 42.086868%. Vendor identifies the scale even when a percentage happens to be below 1.

## Processing decisions

1. `ingest.py` reads the KPI file one row at a time. It assigns sorted sites round-robin to four worker processes. All three sectors of a site stay together. The parent sends batches of at most 512 rows per worker. A full OS pipe blocks the reader until the worker catches up.
2. Each worker keeps the highest numeric ingest sequence per cell and slot. When its latest slot is H, it finalizes only slots strictly older than H minus 24. This retains the exact two-hour boundary. At most 25 slot buckets remain open per worker. End of input flushes the tail. A row beyond the allowed bound raises an error.
3. Winners go into a separate SQLite file per worker under `work/`. The analysis pass scans one cell at a time in slot order, using the primary key. Memory holds the rolling buffers, per-cell calculation arrays and the compact map and report. The full raw feed stays on disk.
4. The first reading contributes zero. For later readings the delta uses the previous observed counter even across gaps. A lower counter contributes its current value. Across 480 first readings and 77 resets the total is 69,477,769,949,492 bytes. The calculation uses integer bytes, 1,000,000,000 bytes per GB and rounding only for display.
5. Only zero availability counts as down. Missing slots and partial availability break a run. Each cell must have at least two consecutive down slots before site merging. Overlapping runs at the same site merge transitively. Adjacent runs without overlap stay separate.
6. The maintenance timestamps are IST. Subtracting 5 hours 30 minutes converts them to UTC, including any date change. One ticket for the same site must cover the entire merged incident. An unused ticket creates no event.
7. The 277,573 arrivals include 5,433 superseded rows. The complete grid reconciles as 272,140 readings + 2,033 missing slots + 2,307 expected silent slots after seven decommissions = 276,480 cell intervals.

## Sleeping-cell evidence

A candidate needs at least 12 consecutive day-2 slots with 300 seconds of availability, zero downlink bytes and zero connected users. A missing reading breaks the run. The immediately preceding counter must be present to establish a zero delta. For the same slots one day earlier, at least 80% must carry traffic and mean connected users must reach five. The baseline uses all slots in the window as the denominator, so missing history cannot by itself qualify a cell.

| Cell | 8 Dec UTC | Minutes | Day 1 slots carrying traffic | Day 1 GB | Day 1 mean users | Day 2 GB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| MH1113-1 | 06:30–11:30 | 300 | 60/60 | 10.47 | 25.5 | 0 |
| MH2722-2 | 05:30–09:00 | 210 | 42/42 | 33.25 | 82.0 | 0 |
| MH9073-1 | 04:50–09:30 | 280 | 56/56 | 26.83 | 53.0 | 0 |
| MH9470-3 | 10:50–14:35 | 225 | 45/45 | 41.75 | 105.8 | 0 |

The time threshold filters brief idle periods. The prior-day test filters cells that are routinely quiet. There is only one comparison day, so the results are suspects for investigation. The counters alone cannot identify the cause.

## Console and API

Select an incident for its sector timelines and maintenance ticket. The cell map covers all 480 cells and 576 slots. Filter by ID, cluster or state, then select a row for details. The sleeping-cell view overlays both days. Switching between UTC and IST changes only the displayed time. Day boundaries remain fixed to the UTC feed.

`output/` contains the self-contained console, `report.json`, `incidents.csv` and `sleepers.csv`. With the local server running, GET requests are available at `/api/report`, `/api/summary`, `/api/incidents`, `/api/cells`, `/api/sleepers` and `/api/traffic_bytes`. Every JSON response, including an unknown-route error, has the top-level field `"handover_ref": "NOC-2561"`.

In `/api/cells`, each character in `states` represents a five-minute slot from the feed start. The codes are `o` available, `d` isolated down, `u` unplanned, `p` planned, `s` sleeping suspect, `.` missing and `x` decommissioned.

## Replay and tests

`rules.json` controls the thresholds and vendor mapping. `rules.py` contains the counter, overlap and maintenance logic. After an initial build, change the relevant rule and run the following command to keep the original output separate.

```sh
python app.py --reuse --out changed
```

For an alternate configuration use `--rules changed_rules.json`. The cache retains raw counters and unscaled PRB values. A replay rereads maintenance windows and cell metadata. Rebuild without `--reuse` after changing the feed, the worker count, the partitioning or deduplication. The cache checks the feed path, size and modification time and the per-cell worker assignment.

```sh
python -m unittest discover -s tests -v
```

The tests cover late duplicates, the time boundary, reset arithmetic, PRB units, missing intervals, site merging, IST conversion, maintenance containment, baseline evidence, parallel replay and JSON responses.

## What I cut

- I used a finite replay of the supplied feed. The reader accepts late rows within the two-hour bound and flushes on end of file. A production collector would need durable offsets and recovery after interruption.
- I kept a single local server and an offline HTML report. A user rebuilds the report for a new feed. Continuous refresh, paging an engineer and remote alert delivery are outside this version.
- The map uses cells and time as its axes. The inventory contains no latitude or longitude.
- I used a same-time, previous-day comparison for sleep detection. With only one baseline day, the detector can miss shorter or intermittent failures and cannot establish weekly patterns.

## Rows per second with 1 worker vs. 4 workers

<!-- benchmark-start -->
Measured on Windows AMD64 with Python 3.13.1. Each run processed 277,573 original arrivals.

| Workers per stage | Median elapsed time | Input rows per second |
| ---: | ---: | ---: |
| 1 | 8.3248 s | 33,343 |
| 4 | 2.1765 s | 127,531 |

Four-worker throughput was 3.82 times the one-worker throughput. Both configurations returned identical reports across 3 runs each.

Throughput divides input rows by the median elapsed seconds, using unrounded times. Each timed run starts new workers, reads all three files, deduplicates into a fresh SQLite cache, computes metrics and detections, and writes the console and exports. Trial order alternates. Server startup, result comparison and temporary directory cleanup are outside the timer. The operating system may cache file reads.
<!-- benchmark-end -->

Run `python benchmark.py` to repeat the measurements. Use `python benchmark.py --write` to refresh this section on another machine. It leaves the normal working cache and saved reports unchanged.

<!-- change-start -->
## Change request

Place the extra file in `data/kpi_late.csv`. After the original four-worker build,
run `python change.py` for the two revised answers. Use `python change.py --open`
for the revised offline console or `python change.py --serve` for the updated API.
The revised exports go to `changed/`. The original cache and output remain intact.

The offline batch bypasses the normal two-hour limit. The highest numeric ingest
sequence wins within the batch and against the original reading. Of 92 arrivals,
69 filled gaps, 23 replaced readings and 0 lost the sequence comparison.
The revised grid contains 272,209 readings.

The fast path recomputes 29 affected cell histories from indexed SQLite reads.
This also corrects the delta at the next observation. Unaffected cell runs come
from the baseline report. A run now needs at least three consecutive down slots
before overlapping runs merge by site. The merged interval must fit in one
approved maintenance window. The optional console also replays unchanged
cached winners for all other metrics and verifies the incremental totals.
Neither path reads the raw KPI feed again.

| Answer | Result |
| --- | ---: |
| A6 · Revised traffic in GB | 69478.50 |
| A7 · Revised unplanned incidents | 20 |

The revised total is 69,478,502,339,438 bytes across the network.
There are 26 incidents, including 6 planned.
<!-- change-end -->
