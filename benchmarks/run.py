"""Benchmark cartograpy against plain GeoPandas + Cartopy + Matplotlib.

For each workflow in benchmarks/workflows/ (``<name>_cartograpy.py`` and
``<name>_baseline.py``, both producing an equivalent figure from the same local
data) it measures:

- logical lines of code: lines holding code, excluding blank lines, comments
  and docstrings (imports included);
- median wall-clock time of ``run()`` over N runs, after one warm-up run;
- peak Python memory allocated during one ``run()`` (tracemalloc);
- import time of the workflow module (cold, informative).

Each implementation runs in its own Python process so imports and caches do
not leak between them. Results go to benchmarks/results/ (CSV + Markdown, with
software versions and machine description); figures to benchmarks/output/.

    python benchmarks/run.py [--runs 5]
"""

import argparse
import csv
import importlib
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import tokenize
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GPKG = ROOT / "examples" / "data" / "civ_districts.gpkg"
CSV = HERE / "data" / "civ_district_area.csv"
WORKFLOWS = {
    "boundaries": "Base map of boundaries",
    "choropleth": "Choropleth (boundaries + indicator)",
    "situation": "Situation map with inset",
}
IMPLEMENTATIONS = ("cartograpy", "baseline")
LIBRARIES = ("cartograpy", "geopandas", "shapely", "pyproj", "cartopy", "matplotlib", "pandas", "numpy")


def logical_lines(path):
    """Lines with code tokens, minus comments, blank lines and docstrings."""
    source = Path(path).read_text(encoding="utf-8")
    code_lines, prev = set(), tokenize.INDENT
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        is_docstring = tok.type == tokenize.STRING and prev in (tokenize.INDENT, tokenize.NEWLINE, tokenize.DEDENT)
        if tok.type not in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
                            tokenize.DEDENT, tokenize.ENDMARKER) and not is_docstring:
            code_lines.update(range(tok.start[0], tok.end[0] + 1))
        if tok.type not in (tokenize.COMMENT, tokenize.NL):
            prev = tok.type
    return len(code_lines)


def worker(module_name, runs, out_png):
    """Runs in a child process: prints one JSON line with the measurements."""
    import matplotlib

    matplotlib.use("Agg")
    import cartopy
    import matplotlib.pyplot as plt

    # Natural Earth layers drawn by Cartopy: bundled copy, no download
    cartopy.config["pre_existing_data_dir"] = str(ROOT / "examples" / "data" / "cartopy")
    sys.path.insert(0, str(HERE / "workflows"))

    t0 = time.perf_counter()
    module = importlib.import_module(module_name)
    import_s = time.perf_counter() - t0

    def once():
        module.run(str(GPKG), str(CSV), out_png)
        plt.close("all")

    once()  # warm-up (font cache, first-draw costs)
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        once()
        times.append(time.perf_counter() - t0)
    tracemalloc.start()
    once()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(json.dumps({"import_s": import_s, "times": times, "peak_bytes": peak}))


def _version(dist):
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(dist)
    except PackageNotFoundError:
        return None


def _ram_gb():
    try:
        if sys.platform == "win32":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            stat = MemoryStatus()
            stat.dwLength = ctypes.sizeof(MemoryStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return round(stat.ullTotalPhys / 1024**3, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3, 1)
    except (AttributeError, OSError, ValueError):
        return None


def environment():
    return {
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "os": platform.platform(),
        "cpu": platform.processor() or platform.machine(),
        "logical_cpus": os.cpu_count(),
        "ram_gb": _ram_gb(),
        "python": platform.python_version(),
        **{lib: _version(lib) for lib in LIBRARIES},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--out", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker:
        return worker(args.worker, args.runs, args.out)

    (HERE / "output").mkdir(exist_ok=True)
    (HERE / "results").mkdir(exist_ok=True)
    rows = []
    for name, label in WORKFLOWS.items():
        for impl in IMPLEMENTATIONS:
            module = f"{name}_{impl}"
            out_png = HERE / "output" / f"{module}.png"
            proc = subprocess.run(
                [sys.executable, __file__, "--worker", module, "--runs", str(args.runs), "--out", str(out_png)],
                capture_output=True, text=True, check=True,
            )
            m = json.loads(proc.stdout.strip().splitlines()[-1])
            rows.append({
                "workflow": label,
                "implementation": "cartograpy" if impl == "cartograpy" else "GeoPandas + Cartopy + Matplotlib",
                "logical_loc": logical_lines(HERE / "workflows" / f"{module}.py"),
                "median_time_s": round(statistics.median(m["times"]), 3),
                "min_time_s": round(min(m["times"]), 3),
                "max_time_s": round(max(m["times"]), 3),
                "peak_memory_mib": round(m["peak_bytes"] / 1024**2, 1),
                "import_time_s": round(m["import_s"], 3),
                "runs": args.runs,
            })
            print(f"{module:28s} {rows[-1]['logical_loc']:3d} LOC  {rows[-1]['median_time_s']:.3f} s  "
                  f"{rows[-1]['peak_memory_mib']:.1f} MiB")

    env = environment()
    with open(HERE / "results" / "benchmark.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (HERE / "results" / "environment.json").write_text(json.dumps(env, indent=2), encoding="utf-8")

    lines = [
        "# Benchmark: cartograpy vs GeoPandas + Cartopy + Matplotlib", "",
        f"Generated by `benchmarks/run.py` on {env['date_utc']}. Same local data for both "
        f"implementations (`examples/data/civ_districts.gpkg`, `benchmarks/data/civ_district_area.csv`); "
        f"time = median of {args.runs} runs of `run()` after one warm-up; memory = peak Python "
        "allocations (tracemalloc) during one run; LOC = logical lines (no blanks, comments, docstrings).", "",
        "| Workflow | Implementation | LOC | Median time (s) | Min–max (s) | Peak memory (MiB) | Import (s) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(f"| {r['workflow']} | {r['implementation']} | {r['logical_loc']} | {r['median_time_s']:.3f} | "
                     f"{r['min_time_s']:.3f}–{r['max_time_s']:.3f} | {r['peak_memory_mib']:.1f} | "
                     f"{r['import_time_s']:.3f} |")
    lines += ["", "## Environment", "", "| | |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in env.items()]
    (HERE / "results" / "benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n-> {HERE / 'results' / 'benchmark.md'}")


if __name__ == "__main__":
    main()
