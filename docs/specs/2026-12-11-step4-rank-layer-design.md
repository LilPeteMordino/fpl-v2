# FPL v2 — Step 4: Rank layer (design)

Status: DRAFT, awaiting approval. Source: the v2 brief, principle 2, sections 2 (top-manager
sample), 4 (rank-aware decision layer) and 8.4 ("EO sample, Protect/Chase captaincy,
differential finder").

## Intent
The goal is overall rank, and rank only moves when you score differently from the
managers around you. Step 4 adds that view. Every pick on the Decision Screen shows how
many of those managers own it. The captain card offers a Protect pick and a Chase pick,
each with its expected effect on your rank. A short list shows differentials worth a
look. Transfers stay as they are: the backtest (below) showed that bending them toward
low ownership costs points in every season.

## Decided by you
- **EO is measured against two groups, phased.** Managers ranked near you drive the
  rank maths. The top 10k are shown alongside as "the template".
- **The captain card shows Protect and Chase side by side, every week** (option A). Each
  has expected points, EO, the expected rank change and a likely range. The engine marks
  one as recommended. There is no toggle.
- **Ownership adds context but doesn't change transfers** (option A). Transfers still come
  from the validated points optimiser. Rank drives only the captain pick.
  - Evidence, from the walk-forward harness on 2023-24 to 2025-26 with the frozen settings,
    using overall ownership as a stand-in for EO. Valuing players at
    xPts × (1 − tilt × ownership) when choosing transfers gave:

    | | 3-season total | vs A |
    |---|---|---|
    | A: points only | 6,809 | – |
    | B, tilt 0.5 | 6,577 | −232 |
    | B, tilt 1.0 | 6,046 | −763 |

    B lost in every season. It did make the team more differential: average XI ownership
    fell from 25% to 20% and 14%, and the weekly swing against the field grew from 14.1
    to 16.5 points.
- From earlier steps: the decision is worked out ahead of time and the app only reads
  it; the Floodlight look; Python 3.12; engine and UI kept separate.

## Goals
- An ownership sample taken after every deadline with no manual step. It covers 1,000
  managers near your rank and 1,000 from the top 10k, with each player's ownership,
  captaincy and EO for both groups.
- An EO estimate for the next gameweek, before its deadline, for every player.
- Protect and Chase captain picks, each with expected points, captain EO (near you and
  top 10k), the expected rank change and a 10th–90th percentile range.
- EO shown on every transfer card, XI player and bench player (near you · top 10k).
- A "Differentials worth a look" section of up to 5 players.
- Everything new carries an **Unvalidated** tag, as the brief requires for a feature with
  no harness result. Each week is logged so it can be scored later.

## Non-goals
- Rank-aware transfers (ruled out above).
- The other section 4 items that aren't in build step 4: price-change timing and
  autosub-based bench ordering. The existing price alerts stay as they are. I'll ask
  you about these when we reach Step 6.
- Chips and the wildcard (Step 5). Pages beyond the Decision Screen (Step 6).
- Mini-leagues and named rivals.

## Anti-goals
- Presenting the rank estimate as more certain than it is. It always shows a range and
  the sample size.
- Recommending Chase by default. The mark follows the expected rank change, which
  usually favours the higher-xPts pick.
- Storing other managers' names or team names. Only the ranks, totals and picks are
  kept, under a sample index, not entry IDs.

## Approaches considered
1. **EO group** — top 10k only (the brief's example), near your rank only, or both.
   You chose both, phased.
2. **Protect vs Chase** — both shown (chosen), one shown based on a target rank, or a
   manual toggle.
3. **Rank-aware transfers** — context only (chosen, backed by the backtest above), or an
   ownership tilt in the optimiser.

## Design

### 1. Ownership sample (`engine/ingest`, `jobs/sample.py`, new workflow)
- **New endpoint:** `leagues-classic/314/standings/?page_standings=N`. This is the
  overall league, 50 managers per page, and deep pages work: page 71,000 returned rank
  ~3.55M. The existing `entry_picks` reads each sampled manager.
- **When:** once per gameweek, the first time 20+ minutes have passed since the deadline
  (picks are hidden until then). A new hourly workflow, `ownership sample`, runs it with a
  90-minute timeout, so the 15-minute refresh job is never held up. It skips if this
  gameweek's sample already exists, and commits under `data/ownership/`.
- **Who:**
  - **Near you:** 20 random pages within ±500,000 places of your latest overall rank,
    1,000 managers. Your rank moved about 500k in each of the last two weeks, so this
    band covers who you can realistically pass.
  - **Top 10k:** 20 random pages from pages 1–200.
  - A fixed seed per gameweek makes the draw reproducible.
- **Stored:** `data/ownership/<season>/gw<N>.parquet`, one row per sampled manager per
  pick: group, sample index, rank, total, element, position, multiplier and the chip
  played. Alongside it, `gw<N>_eo.parquet`: element, group, owned %, captain %, EO
  (owned + captain extra, i.e. the sum of multipliers ÷ managers).
- **Cost:** 40 standings calls plus 2,000 picks calls at the existing 1 request per
  second, about 35 minutes.

### 2. EO for the next gameweek (`engine/rank/eo.py`, new, pure)
You can't see anyone's picks before a deadline, so the estimate starts from the last
sample:
- **Ownership:** sampled ownership × (overall ownership now ÷ overall ownership at the
  sampled deadline), capped at 100%. Both overall figures come from bootstrap
  snapshots. This carries this week's transfer trends into the sample.
- **Captaincy:** each sampled manager is assumed to captain the player in their XI with
  the highest engine xPts for the coming gameweek.
- **Check:** after each deadline, the new sample gives the true captain choices. The
  hit rate of this rule is logged and shown in the footer ("captain model: 71% right
  last GW"). If it falls under 50% for three weeks, I'll bring you a fix rather than
  tune it quietly.
- **Players not in the sample** (new signings) get the near-you ownership scaled from
  overall ownership.

### 3. Expected rank change (`engine/rank/sim.py`, new, pure)
- **Points distributions:** each player's gameweek points are drawn from an empirical
  table. For each position and xPts band (0.5-point bands), it holds the actual points
  distribution of every player-gameweek in 2023-24 to 2025-26, with xPts from the
  frozen model as the harness computed it. That's about 60k rows, stored as a small
  parquet file in `engine/rank/` and rebuilt by a script. No 2026-27 rows are used.
- **One simulation, 5,000 draws:**
  - Every player in your XI and in the sampled near-you XIs gets a points draw, shared
    across teams, so the same player scores the same in your team and theirs.
  - Each sampled manager's gameweek score is their XI plus their predicted captain.
    Players with zero chance of playing score 0; there are no autosubs in v1.
  - Your score is computed once per captain candidate.
- **Captain candidates:** the players in your recommended XI. The vice is the
  highest-xPts XI player other than the captain.
- **Field totals:** each sampled manager's total before the coming gameweek is their
  standings total at sampling time plus their score in the gameweek just played, worked
  out from their stored picks and the post_gw live points (no autosubs). Your total
  comes from your entry history.
- **Rank change for candidate c:** in each draw, count the sampled managers you are
  ahead of after the gameweek. Subtract the number you are ahead of now. Then multiply
  by the band width ÷ the sample size: 1,000,000 ÷ 1,000 = 1,000 managers each, smaller
  if the band is clipped at rank 1. Positive means you climb. The mean over the draws is
  the expected change; the 10th and 90th percentiles give the range.
- **Protect** = the candidate with the best 10th percentile (smallest downside).
  **Chase** = the candidate with the best 90th percentile (biggest upside), if it's a
  different player; otherwise the card says "No real chase option this week". The
  candidate with the higher expected change is marked **Recommended**, and the headline
  and predictions log use it.
- Simplifications are listed under the card's "Why": no teammate correlation and no
  autosubs.

### 4. Differential finder (`engine/rank/differentials.py`, new, pure)
- Up to 5 players. Each has EO near you under 10%, xMins of 75 or more, and the best
  next-5-GW xPts total among those you could buy with one transfer: same position,
  within your bank plus the sell value of your lowest-xPts player in that position, and
  within the 3-per-club limit.
- Each shows its EO (near you · top 10k), next-5 xPts and fixtures, and a variance badge.
  The badge is the chance of 10+ points in the next gameweek, from the table in
  section 3: Low under 8%, Medium 8–15%, High over 15%.
- Its "why" shows how its 5-GW total compares with the owned player it would replace.

### 5. Decision payload v2 (`engine/decision.py`)
`SCHEMA_VERSION = 2`. New and changed keys:
- `ownership`: sample GW, sample sizes, when it was taken, and the captain-model hit
  rate. If there's no sample yet, the value is `null` and the rest of this list is
  omitted.
- `captain`: gains `protect` and `chase` blocks (player, xpts, eo_near, eo_top,
  rank_mean, rank_p10, rank_p90, recommended). The existing captain and vice fields
  follow the recommended pick.
- Every player entry gains `eo_near` and `eo_top`.
- `differentials[]` as in section 4.
- The app still reads v1 files, which have no rank blocks.

### 6. Screen (`app/templates`, Floodlight)
- **Captain card:** two columns, Protect and Chase. Each shows name, fixture, xPts,
  "EO 64% near you · 88% top 10k", the expected rank change ("+120k", with a range
  bar from p10 to p90), and a lime **Recommended** chip on one of them. An **Unvalidated**
  tag sits in the card header. Phone: stacked.
- **Transfer cards, pitch and list:** a small EO line under each player.
- **Differentials section:** below the transfers; five compact rows with the variance
  badge, Unvalidated tag.
- **Footer:** sample size and age, and the captain-model hit rate.
- **No sample yet:** the captain card looks as it does today, with "Ownership sample
  arrives after the GW15 deadline."

### 7. Logging and checking it later
- **pre_deadline predictions log:** adds the Protect and Chase picks, both rank
  estimates, the predicted captain EO, and the differentials list.
- **post_gw scoring:** adds your actual rank change and where it fell in the predicted
  range for the captain you actually picked.
- **After each deadline:** the sample job logs the captain-model hit rate.
- These rows feed the Step 6 track record. They're the only possible validation, since
  no ownership history exists.

### 8. Tests
- Sampling, on recorded fixtures:
  - pages are drawn within the band;
  - a rank near the top clamps the band at page 1;
  - names are never stored;
  - a manager who missed the deadline (404 or no picks) is skipped and counted;
  - the job is idempotent.
- EO maths: owned + captain extra; triple captain counts 3; a bench player counts 0;
  the transfer-trend scaling is capped at 100%.
- Simulation:
  - It's deterministic with a seed.
  - If every sampled manager has your exact XI and captain, every candidate gives a
    rank change of 0.
  - A captain owned by nobody has a wider range than one owned by everybody.
  - Protect and Chase follow the stated rules.
- Differentials: they respect the budget, the club limit and the EO threshold, and the
  list is empty when nothing qualifies.
- Payload v2 golden file; the renderer draws both v1 and v2 files.
- The existing 163 tests stay green and the backtest totals stay unchanged.

### 9. Acceptance (shown to you before moving on)
- `pytest -q` passes and CI is green.
- The first real sample, taken after the GW15 deadline (Sat 12 Dec, 13:30 UTC):
  - sample sizes, run time, the top-10 EO players for both groups;
  - the captain-model hit rate for GW15;
  - a spot check of 3 sampled managers against the FPL site.
- The GW16 screen before its deadline (Sat 19 Dec, 11:00 UTC), on desktop and phone,
  with real Protect/Chase numbers and differentials.
- After GW16 finishes: your actual rank change against the predicted range.

## My calls (check these)
- **Sample sizes and band:** 1,000 + 1,000 managers, ±500k places, 20 random pages
  each. EO error is about ±1.5 points.
- **Captain prediction:** sampled managers captain their highest-xPts player. It's
  simple, and it's checked every week.
- **Points distributions:** empirical, from the three pre-holdout seasons, by position
  and xPts band, with no teammate correlation in v1.
- **Thresholds:** differential EO under 10%, xMins 75+, variance badge cut-offs 8% and 15%.
- **Recommended** follows the higher expected rank change. Protect and Chase follow
  the downside and upside percentiles.
- **A separate hourly workflow** for the sample, so the 15-minute refresh is never
  delayed.

## Left to the builder
Module and function names beyond those above, the parquet layout details, the CSS for
the new blocks, fixture contents, and how the empirical points table is binned at the
extremes.
