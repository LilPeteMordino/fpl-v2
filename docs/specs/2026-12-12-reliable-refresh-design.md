# Reliable refresh (short design)

Status: trigger chosen by the user, 12 Dec 2026 (cron-job.org).

## Why
GitHub started 3 of about 200 scheduled refreshes between 10 and 12 Dec and missed the GW15
pre-deadline snapshot completely. Step 1's acceptance (fresh data before the deadline with no
manual step) is not met.

## Approaches
| Option | Trade-off |
|---|---|
| **cron-job.org starts the workflow (chosen)** | No PC needed. It stores a GitHub token limited to Actions on this repo |
| Windows Task Scheduler | Fails whenever the PC is off |
| Cloudflare Worker | Same result, more setup |

## What changes
1. **Outside trigger.** cron-job.org starts `refresh.yml` every 15 minutes with no inputs, so
   it is a normal tick. The user sets it up (`docs/setup-refresh-trigger.md`); no secret is
   stored in the repo. GitHub's own schedule stays as a backup.
2. **Late runs count.** The pre-deadline snapshot may start from 150 down to 10 minutes before
   the deadline (was 60). Runs take under a minute.
3. **A miss is reported once.** The first run after a deadline that has no pre-deadline
   snapshot writes `data/missed/<season>_gw<N>.json` and then fails, after committing, so
   GitHub can email the owner. Later runs stay quiet. cron-job.org separately reports when it
   can't start the workflow.

GW15 was missed, so the first run after this is merged fails once, for GW15. That shows the
alert working.

## Done when
- Tests cover the window edges, one report per miss, and no report when the snapshot exists.
- GW16's pre-deadline snapshot (19 Dec, 11:00 UTC) arrives with no manual step.
