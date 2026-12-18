# Maintenance notes

This file is for Claude's weekly tune-up. README.md and the repo description are the owner's to edit freely;
nothing in the code reads them.

## Files
| File | What it is |
|---|---|
| `watch.py` | the checker |
| `config.json` | filters, target areas, big-company list, company boards |
| `.github/workflows/watch.yml` | the 10-minute schedule |
| `state/seen.json` | short hashes of every posting already seen, with the date first seen |
| `state/health.json` | per-source status: `last_ok`, or `failing_since` / `fail_runs` / `last_error` |
| `logs/alerts.jsonl` | one line per alert: company, title, url, source, reason, `minutes_after_posting`, `pushed` |

## Weekly tune-up checklist
- `state/health.json`: list sources with `failing_since`. Fix or remove bad board slugs in `config.json`.
- `logs/alerts.jsonl`: alert count for the week, median `minutes_after_posting`, any noise to filter out.
- Missed roles: compare rows the daily check added to the tracker this week against alerts.jsonl.
  A matching role that never alerted means a filter or source gap.
- Feedback from the owner ("stop sending X", "add company Y") goes into `config.json`.
- Research new lists or company boards worth adding; add them to `config.json` or `watch.py`.
- Actions tab: confirm runs are green and starting roughly every 10 minutes.

## Finding new company boards
Download SimplifyJobs `.github/scripts/listings.json` (dev branch) and run
`python3 -I tools/find_boards.py listings.json config.json`. It lists boards of companies that post in the
target areas and aren't in `config.json` yet. Add the good ones, run the workflow once, then drop any that
show `failing_since` in `state/health.json`. A board that starts working records its current postings
quietly, so adding boards never floods alerts. Workday calls run one at a time and need the
`Accept-Language` header, or Workday answers 429.
