# Internship watcher

Checks for new Summer 2027 tech internships every 10 minutes and sends a Pushover
notification to your phone when one matches. No Claude usage: it's a plain Python
script on GitHub Actions.

## What alerts
- Real tech roles: SWE, AI/ML, data, cloud, security, embedded, IT (not help desk or tech support).
- Any company in NJ, NYC, PA, DC, Maryland, Northern Virginia (Lorton, Arlington, Ashburn and nearby),
  and the Minneapolis / Eden Prairie area. Minnesota alerts are high priority.
- Anywhere else in the US only for large companies. Remote roles only for large companies.
- Senior-only, grad-degree, non-tech and non-summer roles are skipped.

Change any of this in `config.json`.

## Sources
- GitHub lists: SimplifyJobs and vanshb03 (listings.json), speedyapply, zapply, sndsh404.
  Simplify checks company career pages about every hour.
- Company boards checked directly (usually faster): Greenhouse, Lever, Ashby and Workday
  companies listed under `ats_boards` in `config.json`.

## Files
| File | What it is |
|---|---|
| `watch.py` | the checker |
| `config.json` | filters, target areas, big-company list, company boards |
| `.github/workflows/watch.yml` | the 10-minute schedule |
| `state/seen.json` | short hashes of every posting already seen, with the date first seen |
| `state/health.json` | per-source status: `last_ok`, or `failing_since` / `fail_runs` / `last_error` |
| `logs/alerts.jsonl` | one line per alert: company, title, url, source, reason, `minutes_after_posting`, `pushed` |

## Setup (one time)
1. In the repo, open Settings > Secrets and variables > Actions and add two repository secrets:
   `PUSHOVER_USER` (your user key from the Pushover app or site) and `PUSHOVER_TOKEN`
   (create an application at pushover.net and copy its API token).
2. Open the Actions tab and run "Internship watcher" once by hand. The first run only records what
   already exists and sends one "watcher is live" notification; later runs alert on new postings.

## Weekly tune-up checklist
- `state/health.json`: list sources with `failing_since`. Fix or remove bad board slugs in `config.json`.
- `logs/alerts.jsonl`: alert count for the week, median `minutes_after_posting`, any noise to filter out.
- Missed roles: compare rows the daily check added to the tracker this week against alerts.jsonl.
  A matching role that never alerted means a filter or source gap.
- Feedback from Muaaz ("stop sending X", "add company Y") goes into `config.json`.
- Research new lists or company boards worth adding; add them to `config.json` or `watch.py`.
- Actions tab: confirm runs are green and starting roughly every 10 minutes.
