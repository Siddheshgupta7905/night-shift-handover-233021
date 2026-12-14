"""Run from the project root with Python 3.10+ and no external dependencies."""
import argparse
import csv
import json
import multiprocessing as mp
import webbrowser
from concurrent.futures import ProcessPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from analysis import REF, analyze_part, assemble, load_windows
from ingest import prepare, read_inventory
from rules import Rules

ROOT = Path(__file__).resolve().parent


def build(data, cache, workers, reuse, rules):
    inventory = read_inventory(data / "cells.csv")
    windows = load_windows(data / "maintenance.csv")
    groups, total = prepare(data, cache, inventory, workers, reuse)
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as pool:
        parts = pool.map(analyze_part, ((p, g, rules) for p, g in groups))
        return assemble(parts, total, windows, rules)


def as_json(obj):
    return json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def render(report):
    web = ROOT / "web"
    template = (web / "index.html").read_text(encoding="utf-8")
    return (template.replace("/* INCLUDE_CSS */", (web / "style.css").read_text(encoding="utf-8"))
            .replace("/* INCLUDE_JS */", (web / "console.js").read_text(encoding="utf-8"))
            .replace("/* REPORT */", as_json(report).replace("<", r"\u003c")))


def output(report, out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(as_json(report), encoding="utf-8")
    (out / "console.html").write_text(render(report), encoding="utf-8")
    for key, fields in [
        ("incidents", "site_id,start_utc,end_utc,minutes,planned,ticket,activity,cells"),
        ("sleepers", "cell_id,start_utc,end_utc,minutes,available_pct,users,traffic_bytes,"
                     "baseline_active,slots,baseline_bytes,baseline_gb,baseline_users")
    ]:
        with (out / (key + ".csv")).open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields.split(","), extrasaction="ignore")
            writer.writeheader()
            for row in report[key]:
                item = dict(row)
                if "cells" in item:
                    item["cells"] = " ".join(item["cells"])
                writer.writerow(item)


def api(report, path):
    if path == "/api/report":
        return 200, report
    key = path.removeprefix("/api/")
    if path.startswith("/api/") and key in ("summary", "incidents", "sleepers", "cells", "traffic_bytes"):
        return 200, {"handover_ref": REF, key: report[key]}
    return 404, {"handover_ref": REF, "error": "Unknown route"}


def handler_for(report):
    html = render(report).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path in ("/", "/index.html", "/console.html"):
                code, mime, data = 200, "text/html", html
            else:
                code, doc = api(report, path)
                mime, data = "application/json", as_json(doc).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_HEAD = do_GET

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Build the night shift handover")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path, default=ROOT / "output")
    parser.add_argument("--cache", type=Path, default=ROOT / "work")
    parser.add_argument("--rules", type=Path, default=ROOT / "rules.json")
    parser.add_argument("--reuse", action="store_true", help="Replay the previous clean cache")
    parser.add_argument("--serve", action="store_true", help="Serve the console and JSON API")
    parser.add_argument("--open", action="store_true", help="Launch the console in a browser")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    print(f"{'Replaying' if args.reuse else 'Processing'} with {args.workers} workers...", flush=True)
    report = build(args.data, args.cache, args.workers, args.reuse, Rules.read(args.rules))
    output(report, args.out)
    s = report["summary"]
    print(f"Clean readings       {s['clean_readings']}\nTraffic (GB)         {s['traffic_gb']}\n"
          f"Unplanned incidents  {s['unplanned']}\nMean PRB (%)         {s['mean_prb_pct']}\n"
          f"Sleeping cells       {','.join(s['sleeping_cells'])}")
    if args.serve:
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(report)) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"Console: {url}  (Ctrl+C to stop)", flush=True)
            if args.open:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    elif args.open:
        webbrowser.open((args.out / "console.html").resolve().as_uri())


if __name__ == "__main__":
    mp.freeze_support()
    main()
