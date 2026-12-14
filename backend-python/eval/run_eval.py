"""
Run the evaluation set against a running reviewer backend and score it.

Usage (from backend-python/):
    python -m eval.run_eval                                   # local backend on :8000
    python -m eval.run_eval --url https://<backend>.vercel.app
    python -m eval.run_eval --label gpt-oss-120b --repeat 2

Metrics
    detection rate   expected bugs that the review reported (keyword match)
    line accuracy    of the detected bugs, how many had the right line (within +/-1)
    false positives  critical/high issues reported on the clean samples
    valid reports    responses that parsed into a real report (not the fallback)
    latency          seconds per review (mean and p95)

Writes eval/results/<timestamp>-<label>.json and .md
"""
import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .cases import CASES

RESULTS_DIR = Path(__file__).parent / "results"
SEVERE = {"critical", "high"}


def expected_line(code: str, find: str) -> int:
    for n, line in enumerate(code.split("\n"), 1):
        if find in line:
            return n
    raise ValueError(f"snippet not found: {find!r}")


def issue_text(issue: dict) -> str:
    parts = [issue.get(k) or "" for k in ("title", "type", "description", "suggestion", "code_snippet", "fix_code")]
    return " ".join(str(p) for p in parts).lower()


def is_fallback(report: dict) -> bool:
    issues = report.get("issues") or []
    return (
        report.get("health_score") == 0
        and len(issues) == 1
        and (issues[0].get("suggestion") or "").startswith("Try again")
    )


def call_review(url: str, case: dict, timeout: float) -> tuple[dict, float]:
    body = json.dumps({"code": case["code"], "language": case["language"]}).encode()
    req = urllib.request.Request(
        url.rstrip("/") + "/api/review", data=body, headers={"Content-Type": "application/json"}
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        data = {"success": False, "error": f"{type(e).__name__}: {e}"}
    return data, time.perf_counter() - start


def score_case(case: dict, data: dict, seconds: float) -> dict:
    out = {"id": case["id"], "language": case["language"], "clean": bool(case.get("clean")),
           "seconds": round(seconds, 2), "ok": False, "valid": False, "expected": [],
           "issue_count": 0, "severe_on_clean": 0, "unmatched_issues": [], "error": None}
    if not data.get("success"):
        out["error"] = data.get("error", "unknown error")
        # a failed request counts as missing every expected issue
        out["expected"] = [
            {"name": e["name"], "category": e["category"],
             "line": expected_line(case["code"], e["find"]), "found": False}
            for e in case["expected"]
        ]
        return out
    report = data["report"]
    out["ok"] = True
    out["valid"] = not is_fallback(report)
    out["health_score"] = report.get("health_score")
    issues = report.get("issues") or []
    out["issue_count"] = len(issues)

    used = set()
    for exp in case["expected"]:
        line = expected_line(case["code"], exp["find"])
        hit = None
        # prefer an issue on the right line, then any issue that matches by keyword
        candidates = sorted(
            range(len(issues)),
            key=lambda i: abs((issues[i].get("line") or 10_000) - line),
        )
        for i in candidates:
            text = issue_text(issues[i])
            if any(k in text for k in exp["keywords"]):
                hit = i
                break
        entry = {"name": exp["name"], "category": exp["category"], "line": line, "found": hit is not None}
        if hit is not None:
            used.add(hit)
            got = issues[hit].get("line")
            entry["reported_line"] = got
            entry["line_ok"] = got is not None and abs(got - line) <= 1
            entry["severity"] = issues[hit].get("severity")
        out["expected"].append(entry)

    for i, issue in enumerate(issues):
        if i not in used:
            out["unmatched_issues"].append(
                {"severity": issue.get("severity"), "title": issue.get("title"), "line": issue.get("line")}
            )
    if case.get("clean"):
        out["severe_on_clean"] = sum(1 for i in issues if i.get("severity") in SEVERE)
    return out


def summarize(rows: list[dict]) -> dict:
    exp = [e for r in rows for e in r["expected"]]
    found = [e for e in exp if e["found"]]
    clean = [r for r in rows if r["clean"] and r["ok"]]
    times = sorted(r["seconds"] for r in rows if r["ok"])
    by_cat = {}
    for e in exp:
        c = by_cat.setdefault(e["category"], [0, 0])
        c[1] += 1
        c[0] += e["found"]
    p95 = times[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))] if times else None
    return {
        "runs": len(rows),
        "requests_ok": sum(r["ok"] for r in rows),
        "valid_reports": sum(r["valid"] for r in rows),
        "expected_issues": len(exp),
        "detected": len(found),
        "detection_rate": round(len(found) / len(exp), 3) if exp else None,
        "line_accuracy": round(sum(e.get("line_ok", False) for e in found) / len(found), 3) if found else None,
        "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_cat.items())},
        "clean_runs": len(clean),
        "false_positives_on_clean": sum(r["severe_on_clean"] for r in clean),
        "extra_issues_per_buggy_case": round(
            statistics.mean(len(r["unmatched_issues"]) for r in rows if r["ok"] and not r["clean"]), 2
        ) if any(r["ok"] and not r["clean"] for r in rows) else None,
        "latency_mean_s": round(statistics.mean(times), 2) if times else None,
        "latency_p95_s": p95,
    }


def pct(x):
    return "n/a" if x is None else f"{x * 100:.0f}%"


def to_markdown(label: str, url: str, summary: dict, rows: list[dict]) -> str:
    s = summary
    lines = [
        f"# Evaluation: {label}",
        "",
        f"- Date: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Backend: {url}",
        f"- Runs: {s['runs']} ({s['requests_ok']} succeeded, {s['valid_reports']} valid reports)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Detection rate | {pct(s['detection_rate'])} ({s['detected']}/{s['expected_issues']}) |",
        f"| Line accuracy (of detected) | {pct(s['line_accuracy'])} |",
        f"| Critical/high issues on clean code | {s['false_positives_on_clean']} (over {s['clean_runs']} runs) |",
        f"| Extra issues per buggy sample | {s['extra_issues_per_buggy_case']} |",
        f"| Latency mean / p95 | {s['latency_mean_s']}s / {s['latency_p95_s']}s |",
        "",
        "Detected by category: " + ", ".join(f"{k} {v}" for k, v in s["by_category"].items()),
        "",
        "## Per case",
        "",
        "| Case | Result | Line | Time |",
        "|---|---|---|---|",
    ]
    for r in rows:
        if not r["ok"]:
            lines.append(f"| {r['id']} | ERROR: {r['error'][:60]} | | {r['seconds']}s |")
            continue
        if r["clean"]:
            res = "clean, no severe issues" if r["severe_on_clean"] == 0 else f"{r['severe_on_clean']} false positive(s)"
            lines.append(f"| {r['id']} | {res} | | {r['seconds']}s |")
            continue
        for e in r["expected"]:
            res = f"found ({e.get('severity')})" if e["found"] else "MISSED"
            line = "" if not e["found"] else (
                "ok" if e.get("line_ok") else f"expected {e['line']}, got {e.get('reported_line')}")
            lines.append(f"| {r['id']}: {e['name']} | {res} | {line} | {r['seconds']}s |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Evaluate the code reviewer against known bugs.")
    ap.add_argument("--url", default="http://localhost:8000", help="backend base URL")
    ap.add_argument("--label", default="run", help="name for this run, e.g. the model")
    ap.add_argument("--repeat", type=int, default=1, help="run every case N times")
    ap.add_argument("--workers", type=int, default=2, help="parallel requests (keep low for rate limits)")
    ap.add_argument("--timeout", type=float, default=90)
    ap.add_argument("--only", nargs="*", help="case ids to run")
    args = ap.parse_args()

    cases = [c for c in CASES if not args.only or c["id"] in args.only] * args.repeat
    print(f"Running {len(cases)} reviews against {args.url} ...")

    def run(case):
        data, secs = call_review(args.url, case, args.timeout)
        row = score_case(case, data, secs)
        mark = "ERR " if not row["ok"] else ("FP  " if row["severe_on_clean"] else "ok  ")
        if row["ok"] and not row["clean"]:
            mark = "ok  " if all(e["found"] for e in row["expected"]) else "MISS"
        print(f"  {mark} {row['id']:32} {row['seconds']:>6}s")
        return row

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(run, cases))

    summary = summarize(rows)
    RESULTS_DIR.mkdir(exist_ok=True)
    stem = f"{datetime.now():%Y%m%d-%H%M%S}-{args.label}"
    (RESULTS_DIR / f"{stem}.json").write_text(
        json.dumps({"label": args.label, "url": args.url, "summary": summary, "rows": rows}, indent=2)
    )
    md = to_markdown(args.label, args.url, summary, rows)
    (RESULTS_DIR / f"{stem}.md").write_text(md)

    s = summary
    print()
    print(f"Detection rate      {pct(s['detection_rate'])}  ({s['detected']}/{s['expected_issues']})")
    print(f"Line accuracy       {pct(s['line_accuracy'])}")
    print(f"False positives     {s['false_positives_on_clean']} critical/high on {s['clean_runs']} clean runs")
    print(f"Valid reports       {s['valid_reports']}/{s['runs']}")
    print(f"Latency             mean {s['latency_mean_s']}s, p95 {s['latency_p95_s']}s")
    print(f"By category         {s['by_category']}")
    print(f"\nSaved eval/results/{stem}.md and .json")


if __name__ == "__main__":
    main()
