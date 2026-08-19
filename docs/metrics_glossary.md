# SaaS Metrics Glossary

Plain-English definitions of every metric this project computes, with the
formula and a worked example using this project's own numbers (from the
2026-08-19 data pull). If you're new to SaaS analytics, read this before the
SQL -- the hard part of this project is knowing *what* to calculate, not
*how* to write the query.

---

## MRR -- Monthly Recurring Revenue

**What it is:** the total subscription revenue you can count on receiving
every month, from customers currently paying you. It excludes one-time fees.

**Formula:**
```
MRR = SUM(monthly subscription price) across all currently active subscriptions
```

**In this project:** `sql/03_mau_mrr.sql` sums `mrr_amount` across every
subscription row active in a given month. Latest value: **$75,690/month**
across 1,458 active subscribers.

**Why it matters more than total revenue:** MRR is *predictable*. A one-time
$50k consulting deal tells you nothing about next month; $50k of MRR tells
you almost exactly what next month looks like (minus churn).

---

## MAU -- Monthly Active Users

**What it is:** the number of distinct users who actually *used the product*
(here: logged in) during the month. This is a usage/engagement metric, not a
billing metric.

**Formula:**
```
MAU = COUNT(DISTINCT user_id) with at least one login event in the month
```

**Common beginner mistake:** confusing MAU with "active subscribers." A user
can be a paying, active subscriber and never log in that month (usage is
declining while billing hasn't caught up yet -- often an early-warning sign
of churn about to happen). Track both. See `sql/03_mau_mrr.sql`, which
computes them side by side deliberately so they can be compared, not merged.

---

## Logo Churn Rate

**What it is:** the percentage of customers you had at the start of a period
who canceled by the end of it. Called "logo" churn because it counts
*company/customer logos*, not revenue.

**Formula:**
```
Logo churn rate = customers lost in period / customers at start of period
```

**In this project:** `sql/04_churn_window_functions.sql` computes this
month-by-month using `LAG()` to compare each user's active/inactive status
this month vs. last month. Average: **6.1% per month** (after excluding the
first month, which had too small a base to be meaningful).

**Why "at start of period," not "average" or "end of period":** using the
start-of-period base is the industry-standard convention and the only one
that isn't distorted by growth. If you use the end-of-period base instead, a
fast-growing company can make a real churn problem look artificially small.

**Related but different -- Revenue Churn:** the same idea but measured in
lost MRR instead of lost customers. A single Enterprise cancellation can
matter more to revenue churn than ten Basic cancellations, even though logo
churn treats them identically. This project doesn't compute it yet -- a
natural extension once you're comfortable with `04_churn_window_functions.sql`.

---

## Cohort Retention

**What it is:** group customers by the month they signed up (their
"cohort"), then track what percentage of each cohort is still subscribed N
months later. Unlike a single churn-rate number, this shows *when* people
drop off and whether that's changing over time across cohorts.

**Formula (per cohort, per month offset):**
```
Retention % = customers from cohort still active at month N / cohort size at month 0
```

**In this project:** `sql/05_cohort_retention.sql` builds this as a "long"
table (one row per cohort x month-offset); `analysis/visualize.py` pivots it
into the triangular heatmap matrix everyone recognizes. Headline read: the
average cohort retains ~74% of users by month 4, and ~49% by month 12.

---

## ARPU -- Average Revenue Per User

**Formula:**
```
ARPU = MRR / active subscribers
```

**In this project:** latest value **$51.91/user/month**, and it's been
climbing -- a sign the mix is shifting toward higher-tier plans (Enterprise
customers churn far less, see `sql/06_churn_drivers.sql`, so as they
accumulate they pull ARPU up).

---

## LTV -- Customer Lifetime Value

**What it is:** the total revenue you can expect from an average customer
over their entire relationship with you. It's the metric that tells you how
much you can afford to spend acquiring a customer (CAC) and still be
profitable.

**Formula (simple approximation used here):**
```
Average customer lifetime (months) = 1 / monthly churn rate
LTV = ARPU x average customer lifetime
```

**Worked example, using this project's numbers:**
```
Average lifetime = 1 / 0.061  ≈ 16.4 months
LTV              = $51.91 x 16.4 ≈ $851
```

**Why this matters for the business case:** if it costs more than ~$851 in
paid ads/sales cost to acquire a customer, that customer is unprofitable on
average -- *unless* you can lower churn (which extends lifetime) or move
more signups toward Enterprise (which raises both ARPU and lifetime at
once, since Enterprise churns at 35% cumulative vs. 58% for Basic). This is
exactly the kind of number a churn-reduction initiative should be justified
against.

---

## A note on all of this being synthetic data

Every number above comes from a data generator (`scripts/generate_data.py`)
with a fixed random seed, not a real company. The point isn't the specific
numbers -- it's that the SQL, the definitions, and the reasoning are exactly
what you'd apply to a real subscription database. Swap in real data and
nothing about the queries changes.
