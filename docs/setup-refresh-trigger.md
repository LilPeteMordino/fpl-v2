# Start the refresh from cron-job.org

GitHub's own schedule skips most runs, so cron-job.org starts the refresh every 15 minutes.
About 10 minutes to set up. Button names may differ slightly.

## 1. Make a GitHub token
1. Open <https://github.com/settings/personal-access-tokens/new> (a fine-grained token).
2. Name: `fpl-refresh`. Expiration: a date after the season ends, such as 30 June 2027.
3. Repository access: **Only select repositories** → `fpl-v2`.
4. Repository permissions: **Actions → Read and write**. Leave everything else alone.
5. Generate it and copy it. GitHub shows it once.

It can start, cancel or switch off this repo's workflows. It can't change code or data. Paste
it only into cron-job.org: never into this repo or a chat.

## 2. Make the cron job
Create an account at <https://cron-job.org>, then **Create cronjob**:

| Field | Value |
|---|---|
| Title | FPL refresh |
| URL | `https://api.github.com/repos/LilPeteMordino/fpl-v2/actions/workflows/refresh.yml/dispatches` |
| Schedule | Every 15 minutes |
| Request method (Advanced) | `POST` |
| Request body | `{"ref":"main"}` |
| Notifications | On: when the job fails, and when it is disabled |

Headers (Advanced):

| Key | Value |
|---|---|
| `Authorization` | `Bearer ` then your token |
| `Accept` | `application/vnd.github+json` |
| `Content-Type` | `application/json` |
| `X-GitHub-Api-Version` | `2022-11-28` |

## 3. Check it
Use **Test run**. Success is status **204**, and a new "refresh data" run appears in the
repo's Actions tab within a minute. If not:
- **401:** the token is wrong or expired, or `Bearer ` is missing.
- **403 or 404:** the token lacks this repo or the Actions permission.
- **422:** the request body is wrong.

## 4. Optional: the ownership sample
It runs once per gameweek and GitHub can skip it too. Clone the job, change `refresh.yml` to
`sample.yml` in the URL, and run it once a day. Extra runs do nothing.

## Emails
A failed workflow emails you if Actions emails are on in GitHub → Settings → Notifications. A
deadline missed without a snapshot fails one run. An expired token shows up as a cron-job.org
failure email.
