# Internship watcher

Checks for new Summer 2027 tech internships every 10 minutes and sends a Pushover
notification to your phone when one matches. No Claude usage: it's a plain Python
script on GitHub Actions.

## What alerts
- Real tech roles: SWE, AI/ML, data, cloud, security, embedded, IT (not help desk or tech support).
- Any company in certain target areas of high priority.
- Anywhere else in the US only for large companies. Remote roles only for large companies.
- Senior-only, grad-degree, non-tech and non-summer roles are skipped.

Change any of this in `config.json`.

## Sources
- GitHub lists: SimplifyJobs and vanshb03 (listings.json), speedyapply, zapply, sndsh404.
  Simplify checks company career pages about every hour.
- Company boards checked directly (usually faster): Greenhouse, Lever, Ashby and Workday
  companies listed under `ats_boards` in `config.json`.

## Setup (one time)
1. In the repo, open Settings > Secrets and variables > Actions and add two repository secrets:
   `PUSHOVER_USER` (your user key from the Pushover app or site) and `PUSHOVER_TOKEN`
   (create an application at pushover.net and copy its API token).
2. Open the Actions tab and run "Internship watcher" once by hand. The first run only records what
   already exists and sends one "watcher is live" notification; later runs alert on new postings.

Maintenance notes for the watcher (file formats and the weekly tune-up) are in `MAINTENANCE.md`.
