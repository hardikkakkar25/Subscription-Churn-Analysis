# Subscription Churn & Cohort Retention Analysis

A full, reproducible SaaS analytics pipeline built from scratch: synthetic
data generation -> SQL data cleaning -> SQL analysis (window functions,
cohort matrices) -> Python visualization -> business recommendations.

Built as Project 1 of a "building in public" series. Every number in this
README is real output from this repo's own code, run against a synthetic
but realistic 3,000-user SaaS dataset with deliberately injected data
quality problems (see [Data Cleaning](#3-data-cleaning-the-part-tutorials-skip)).

**New to SaaS metrics?** Read [`docs/metrics_glossary.md`](docs/metrics_glossary.md)
first -- it defines MRR, churn, LTV, ARPU and cohort retention with worked
examples using this project's own numbers.

---

## The business problem

Most SaaS businesses don't have a traffic problem -- they have a leaky
bucket problem. Acquiring a customer costs money up front; you only become
profitable on that customer if they stick around long enough to pay back
that cost and then some. That means **retention, not just growth, is what
determines whether a subscription business actually works.**

This project answers four questions a real SaaS business would ask its data
team:
1. Is revenue actually growing, or just user count? (MRR vs MAU)
2. What fraction of customers are we losing each month, and is it getting
   better or worse? (logo churn rate)
3. *When* do customers actually drop off after signing up? (cohort retention)
4. *Who* churns the most, and is there an early warning sign we can act on?
   (churn drivers)

---

## Quick start

```bash
pip install -r requirements.txt
./run_all.sh
```

This regenerates everything from scratch: synthetic raw data ->
`data/subscription_churn.db` (SQLite) -> the four charts in
`outputs/charts/`. The random seed is fixed, so every run produces identical
numbers -- a basic reproducibility guarantee any real pipeline should have.

Prefer to run the stages yourself, or poke around in a SQL client?

```bash
python3 scripts/generate_data.py     # -> data/raw/*.csv (messy, synthetic)
python3 scripts/build_database.py    # -> data/subscription_churn.db (cleaned)
python3 analysis/visualize.py        # -> outputs/charts/*.png
sqlite3 data/subscription_churn.db   # explore the clean tables directly
```

---

## 1. Data model

Three tables, modeling the minimum a subscription business needs to answer
the questions above: who the customer is, what they're paying for and when,
and whether they're actually using the product.

```
users                    subscriptions                events
------------------       ------------------------     ------------------
user_id (PK)        -->  user_id (FK)                 user_id (FK)
signup_date               subscription_id (PK)         event_id (PK)
acquisition_channel        plan_tier                    event_type
country                    mrr_amount                   event_date
engagement_tier             start_date / end_date
                            status (active/canceled/upgraded)
```

Key design choice: a subscription's `status` field describes what
*eventually happened* to that specific row (it got canceled, or the
customer upgraded off it, or it's still running) -- it is **not** a flag for
"was this customer ever active." A customer who upgraded from Basic to Pro
has two subscription rows: one `upgraded` (their real, completed Basic
period) and one `active` (their current Pro period). Both rows count toward
historical MRR for the months they covered. Getting this distinction wrong
is a common source of double-counted or missing revenue in real churn
analyses.

Full DDL: [`sql/01_schema.sql`](sql/01_schema.sql). Data generation logic
(including exactly how churn probability is modeled) is in
[`scripts/generate_data.py`](scripts/generate_data.py).

---

## 2. Why synthetic data, and how churn was modeled

Public churn datasets exist, but they don't let you verify your own SQL --
you never know if 15% churn is "correct" for the dataset. Instead,
`scripts/generate_data.py` **simulates 3,000 users month-by-month** from
signup to churn/upgrade/today, with a ground-truth churn model built in:

- Each user gets a hidden `engagement_tier` (low/medium/high), which sets
  their expected monthly logins **and** their monthly churn hazard.
  Low-engagement users churn ~10x more often than high-engagement users.
- Plan tier modifies churn hazard too: Enterprise customers churn at half
  the rate of Basic customers.
- A small chance of upgrading tier is included, which produces the
  `upgraded` subscription rows described above.

This means when the analysis later "discovers" that low-engagement users
churn far more, that's not a coincidence -- it's a check that the SQL
correctly recovered a signal that was deliberately planted. That's the same
sanity-checking instinct you should bring to a first analysis of a real,
unfamiliar dataset: does the answer make sense given what you already know?

---

## 3. Data cleaning (the part tutorials skip)

Real event exports are never clean. Three problems were deliberately
injected into the raw data, and fixed in [`sql/02_data_cleaning.sql`](sql/02_data_cleaning.sql):

| Problem | Cause (simulated) | Fix | Result |
|---|---|---|---|
| Duplicate event rows | Retried write re-inserted the same row | `ROW_NUMBER() OVER (PARTITION BY event_id)`, keep first | 1,241 duplicates removed from 125,389 raw events |
| Overlapping subscription periods | Billing system double-charged for a few days during a plan upgrade | `LEAD()` to find each user's next subscription, clamp `end_date` so periods can't overlap | Fixed on 60 affected users, zero rows dropped |
| Missing login events for some active users | Logging pipeline gap | **Not silently patched** -- flagged in a `qa_missing_engagement_data` view instead | 32 active users flagged for the eng team, not faked |

**The mistake worth calling out:** the first version of the dedup query
grouped by `(user_id, event_type, event_date)` instead of the primary key.
That looked reasonable, but `event_date` only has day-level granularity, so
a genuinely active user logging in twice in one day was indistinguishable
from a true duplicate -- that version silently deleted **14,000 real rows
(11% of the table)**. Caught it by checking the before/after row counts
against the expected ~1% injection rate before trusting the result. Lesson:
always sanity-check a cleaning step's *magnitude*, not just that it ran
without an error.

---

## 4. MAU & MRR

<img src="outputs/charts/01_mrr_mau_trend.png" width="700" alt="MRR and MAU trend chart">

MRR (billing) and MAU (usage) are tracked side by side on purpose -- they
measure different things and a healthy business needs both to move together.
Query: [`sql/03_mau_mrr.sql`](sql/03_mau_mrr.sql).

**As of the latest month in the data (2026-08):**
- MRR: **$75,690/month**, across 1,458 active subscribers
- MAU: **1,301** users with at least one login
- ARPU: **$51.91**/user/month (climbing over time as the mix shifts toward
  Enterprise -- see [section 7](#7-what-actually-predicts-churn))

Both curves peak around April 2026 and decline together in the months after
-- exactly the kind of pattern worth a closer look in a real business (did a
pricing or support change happen around then?).

---

## 5. Churn rate, computed with SQL window functions

<img src="outputs/charts/02_monthly_churn_rate.png" width="700" alt="Monthly churn rate trend chart">

**Logo churn rate** = customers lost this month / customers you had at the
*start* of the month. The full query is in
[`sql/04_churn_window_functions.sql`](sql/04_churn_window_functions.sql); the
technique:

```sql
-- Simplified excerpt -- see the full file for the complete CTE chain
LAG(is_active) OVER (PARTITION BY user_id ORDER BY month_start) AS was_active_last_month
```

Build a per-user, per-month "active?" flag, then use `LAG()` to pull each
user's status from the *previous* row onto the current one, in the same
query. A churn event is simply `was_active_last_month = 1 AND is_active = 0`
-- no self-joins required. This pattern (window function to compare a row
to its predecessor) is one of the most broadly useful things to know in SQL;
it shows up anywhere you need month-over-month or day-over-day deltas.

**Average logo churn rate: 6.1% per month** (the very first month is
excluded from that average -- it only had 4 users in the base, so one
cancellation swung the rate to 50% and would have distorted the number).

---

## 6. Cohort retention matrix

<img src="outputs/charts/03_cohort_retention_heatmap.png" width="800" alt="Cohort retention heatmap">

Grouping users by signup month and tracking what % of each cohort is still
active N months later shows *when* people drop off, not just how many.
Query: [`sql/05_cohort_retention.sql`](sql/05_cohort_retention.sql) (produces
the long-format table); `analysis/visualize.py` pivots it into this matrix.
Raw data also exported to
[`outputs/cohort_retention_matrix.csv`](outputs/cohort_retention_matrix.csv).

**Reading the matrix:** every cohort loses roughly a quarter of its users in
the first 3 months, then the drop-off rate slows down and flattens. By month
12, the average cohort retains about **48.5%** of its original signups. The
pattern is consistent across cohorts (no single month looks structurally
broken), which itself is a finding -- it means churn is a steady product/fit
issue to solve, not a one-off incident to investigate.

---

## 7. What actually predicts churn?

<img src="outputs/charts/04_churn_drivers.png" width="900" alt="Churn drivers comparison charts">

Three cuts of the same underlying "did this user ever cancel?" outcome,
computed in [`sql/06_churn_drivers.sql`](sql/06_churn_drivers.sql):

| Cut | Highest-churn segment | Lowest-churn segment |
|---|---|---|
| Plan tier | Basic -- 58% | Enterprise -- 35% |
| Acquisition channel | Paid Ads -- 58% | Organic Search -- 50% |
| **Month-1 login count** | **<2 logins -- 66%** | **2+ logins -- 38%** |

The plan-tier and channel cuts show real but modest differences. **Month-1
engagement is the strongest signal in the data**: users who log in fewer
than 2 times in their first month churn at nearly double the rate of users
who don't. Channel differences are noisy enough here that they're not worth
leading with -- a useful reminder that not every cut of the data produces an
equally strong story, and the honest move is to say so rather than force a
narrative onto a weak signal.

---

## 8. Recommendations

Three actions a Product Manager could act on directly from this analysis:

1. **Build a month-1 activation intervention.** Users with fewer than 2
   logins in their first month are the single highest-risk segment in the
   data (66% eventual churn). A simple trigger -- an email or in-app nudge
   after 10 days of low activity -- targets the highest-leverage moment
   instead of trying to win back users after they've already decided to leave.
2. **Re-evaluate Paid Ads as an acquisition channel.** It has the highest
   volume *and* the highest churn rate of any channel. If CAC for Paid Ads
   is similar to Organic/Referral, its effective LTV:CAC is worse than the
   channel mix suggests -- worth checking against real ad spend data.
3. **Invest in the Basic -> Pro upgrade path.** Enterprise customers churn
   at little more than half the rate of Basic customers, and ARPU has
   already been climbing as the mix shifts upward. A deliberate
   upgrade-nudge campaign (not just relying on organic upgrades) compounds
   both retention and revenue per user at once.

---

## Repo structure

```
scripts/generate_data.py       synthetic data generator (raw, intentionally messy)
scripts/build_database.py      loads raw CSVs -> SQLite, runs schema + cleaning SQL
sql/01_schema.sql              clean table definitions
sql/02_data_cleaning.sql       dedup, overlap-fix, missing-data QA view
sql/03_mau_mrr.sql             MAU + MRR by month
sql/04_churn_window_functions.sql   logo churn rate via LAG()
sql/05_cohort_retention.sql    cohort retention matrix (long format)
sql/06_churn_drivers.sql       churn by plan tier / channel / month-1 engagement
analysis/visualize.py          runs the SQL above, produces outputs/charts/*.png
docs/metrics_glossary.md       MRR / churn / LTV / ARPU / cohort retention, defined
outputs/charts/                the four charts embedded in this README
outputs/cohort_retention_matrix.csv
run_all.sh                     regenerates everything from scratch
```

`data/raw/*.csv` and `data/*.db` are gitignored -- they're build artifacts,
not source. Run `./run_all.sh` to produce them locally.

---

## What's next

This is Project 1 of a series. Possible extensions to this specific project
(left as future work, not done here, in the interest of shipping v1):
- Revenue churn (MRR-weighted, not just customer-count) alongside logo churn
- A simple logistic regression to predict churn probability per user,
  benchmarked against the "month-1 engagement" heuristic found here
- Swapping the synthetic data for a real (anonymized or public) dataset to
  see which assumptions from the generator hold up

---

*Built as part of a 30-day data analytics building-in-public series.*
