# Evaluation: baseline, openai/gpt-oss-20b

- Date: 2026-12-14
- Backend: https://code-reviewer-ai-backend-three.vercel.app (production, Vercel)
- Model: openai/gpt-oss-20b on Groq, temperature 0, reasoning_effort low, JSON mode
- Dataset: 21 cases (18 with 19 known bugs, 3 clean), each run twice = 42 reviews
- Scoring: same rules as eval/run_eval.py (keyword match on the reported issue, line within +/-1)

| Metric | Value |
|---|---|
| Requests that returned a report | 40 / 42 (95%) |
| Detection rate, all runs | 95% (36/38) |
| Detection rate, when a report came back | 100% (36/36) |
| Line accuracy of detected bugs | 100% (36/36) |
| Critical/high issues on clean code | 0 (6 clean runs, 0 issues of any severity) |
| Extra issues per buggy sample | 0.38 |
| Same result in both runs | 19/19 expected bugs |
| Latency mean / p95 / max | 5.4s / 7.2s / 7.5s |

Detected by category: security 14/14, bug 20/22, performance 2/2.
Severity given to detected bugs: 29 high, 5 critical, 2 low.

## Failures

Both misses were the same case, `js_off_by_one` (`i <= items.length`): Groq returned
`400 json_validate_failed` ("Failed to generate JSON") in both runs. The model did not miss
the bug; the response never arrived. At temperature 0 the failure repeats exactly.

Fix (app.py `_call_groq`): retry JSON mode once on `json_validate_failed`, then make a last
attempt without JSON mode and rely on our own parser. To be re-measured after deploy.

## Caveats

- Small dataset (21 cases); single-bug snippets are easier than real files.
- Detection uses keyword matching, which is lenient (for example "==" counts for the Java
  string comparison). Spot-check MISSED/found rows when changing prompts.
- Only 3 clean samples, so the false-positive number is a weak signal.
