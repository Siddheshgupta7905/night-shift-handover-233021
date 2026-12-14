"""End-to-end benchmark with clean caches and identical-result checks."""
import argparse
from pathlib import Path
import platform
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from app import ROOT, build, output
from rules import Rules

BEGIN = "<!-- benchmark-start -->"
END = "<!-- benchmark-end -->"


def run(data, rules_file, trials):
    if trials < 1:
        raise ValueError("At least one trial is required")
    durations = {1: [], 4: []}
    baseline = None
    for trial in range(trials):
        order = (1, 4) if trial % 2 == 0 else (4, 1)
        for workers in order:
            with TemporaryDirectory(dir=ROOT) as tmp:
                tmp = Path(tmp)
                start = perf_counter()
                report = build(data, tmp / "cache", workers, False, Rules.read(rules_file))
                output(report, tmp / "out")
                elapsed = perf_counter() - start
                if baseline is None:
                    baseline = report
                if report != baseline:
                    raise RuntimeError("Benchmark stopped because reports differ")
                durations[workers].append(elapsed)
                print(f"Trial {trial+1}/{trials} | {workers} worker(s) | {elapsed:.4f} s",
                      flush=True)
    return baseline["summary"]["raw_rows"], durations


def table(count, times):
    med = {n: median(times[n]) for n in (1, 4)}
    rows = [
        f"Measured on {platform.system()} {platform.machine()} with Python "
        f"{platform.python_version()}. Each run processed {count:,} original arrivals.",
        "",
        "| Workers per stage | Median elapsed time | Input rows per second |",
        "| ---: | ---: | ---: |",
    ]
    for n in (1, 4):
        rows.append(f"| {n} | {med[n]:.4f} s | {count/med[n]:,.0f} |")
    rows += ["", f"Four-worker throughput was {med[1]/med[4]:.2f} times the one-worker "
             f"throughput. Both configurations returned identical reports across "
             f"{len(times[1])} runs each.",
             "", "Throughput divides input rows by the median elapsed seconds, using "
             "unrounded times. Each timed run starts new workers, reads all three files, "
             "deduplicates into a fresh SQLite cache, computes metrics and detections, "
             "and writes the console and exports. Trial order alternates. Server startup, "
             "result comparison and temporary directory cleanup are outside the timer. "
             "The operating system may cache file reads."]
    return "\n".join(rows)


def update_readme(path, content):
    old = path.read_text(encoding="utf-8")
    if old.count(BEGIN) != 1 or old.count(END) != 1 or old.index(BEGIN) >= old.index(END):
        raise ValueError("README benchmark markers are missing or ambiguous")
    path.write_text(old.split(BEGIN)[0]+BEGIN+"\n"+content+"\n"+END+old.split(END)[1],
                    encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--rules", type=Path, default=ROOT / "rules.json")
    parser.add_argument("--write", action="store_true", help="Refresh only the README benchmark")
    args = parser.parse_args()
    result = table(*run(args.data, args.rules, args.trials))
    print(result)
    if args.write:
        update_readme(ROOT / "README.md", result)
        print("Updated the benchmark in README.md")


if __name__ == "__main__":
    main()
