# Daily collection

The gazette of the municipalities of Pernambuco (AMUPE), collected every day by the
[Daily collection](https://github.com/Pauloh7/scraping-fleet/actions/workflows/daily.yml) workflow.
A day is only `ok` when the totals the site announces, the articles listed, the articles read
and the codes in the day's PDF editions are the same. Weekends usually end as `confirmed_empty`:
every entity answered that it has no article. `fleet.db` (SQLite) has the full verdict of every run.

The open solicitations of North Carolina are collected after it: [ncevp.md](ncevp.md) says what
opened, closed or changed between the last two runs proven complete.

**16 of 16 days proven complete, 6,017 items.** Bad runs: 3.

| Day | | Verdict | Items | Minutes | Runs | Why |
|---|---|---|---:|---:|---:|---|
| 2027-01-01 | Fri | `confirmed_empty` | 0 | 32 | 1 | every group announced zero, with the site's exact message |
| 2026-12-31 | Thu | `ok` | 723 | 154 | 1 | announced = listed = detailed = 723 in 193 groups, equal to the 723 ids of 1 independent checks |
| 2026-12-30 | Wed | `ok` | 806 | 169 | 1 | announced = listed = detailed = 806 in 193 groups, equal to the 806 ids of 2 independent checks |
| 2026-12-29 | Tue | `ok` | 675 | 146 | 1 | announced = listed = detailed = 675 in 193 groups, equal to the 675 ids of 2 independent checks |
| 2026-12-28 | Mon | `ok` | 197 | 67 | 1 | announced = listed = detailed = 197 in 193 groups, equal to the 197 ids of 2 independent checks |
| 2026-12-27 | Sun | `confirmed_empty` | 0 | 32 | 1 | every group announced zero, with the site's exact message |
| 2026-12-26 | Sat | `confirmed_empty` | 0 | 32 | 1 | every group announced zero, with the site's exact message |
| 2026-12-25 | Fri | `confirmed_empty` | 0 | 32 | 1 | every group announced zero, with the site's exact message |
| 2026-12-24 | Thu | `ok` | 520 | 120 | 2 | announced = listed = detailed = 520 in 193 groups, equal to the 520 ids of 1 independent checks |
| 2026-12-23 | Wed | `ok` | 779 | 165 | 1 | announced = listed = detailed = 779 in 193 groups, equal to the 779 ids of 2 independent checks |
| 2026-12-22 | Tue | `ok` | 698 | 151 | 1 | announced = listed = detailed = 698 in 193 groups, equal to the 698 ids of 2 independent checks |
| 2026-12-21 | Mon | `ok` | 446 | 107 | 3 | announced = listed = detailed = 446 in 193 groups, equal to the 446 ids of 2 independent checks |
| 2026-12-20 | Sun | `confirmed_empty` | 0 | 32 | 1 | every group announced zero, with the site's exact message |
| 2026-12-19 | Sat | `confirmed_empty` | 0 | 33 | 1 | every group announced zero, with the site's exact message |
| 2026-12-18 | Fri | `ok` | 606 | 135 | 1 | announced = listed = detailed = 606 in 193 groups, equal to the 606 ids of 2 independent checks |
| 2026-12-17 | Thu | `ok` | 567 | 128 | 1 | announced = listed = detailed = 567 in 193 groups, equal to the 567 ids of 2 independent checks |
