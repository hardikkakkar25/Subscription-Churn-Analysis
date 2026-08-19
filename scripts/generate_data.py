"""
Generate synthetic SaaS subscription data for the churn/cohort analysis project.

Why synthetic and not a public dataset?
A generator lets us CONTROL the ground truth: we decide exactly which users
churn and why (low engagement, plan tier) so that later, when the SQL/analysis
"discovers" that low-engagement users churn 3-4x more often, we can verify the
pipeline is actually correct instead of just hoping the numbers look plausible.

We also deliberately inject realistic data-quality problems (duplicate events,
overlapping subscription periods, missing event logs) because real production
exports always have these, and cleaning them in SQL is one of the core skills
this project is meant to demonstrate.

Output: three "raw" (messy) CSVs in data/raw/, which the pipeline later loads
into SQLite and cleans with SQL.
"""

import numpy as np
import pandas as pd
from pathlib import Path
from datetime import date, timedelta

SEED = 42
rng = np.random.default_rng(SEED)

N_USERS = 3000
SIGNUP_START = date(2024, 6, 1)
SIGNUP_END = date(2026, 6, 1)
ANALYSIS_DATE = date(2026, 8, 19)  # "today" the data was pulled

PLAN_TIERS = ["Basic", "Pro", "Enterprise"]
PLAN_PRICE = {"Basic": 15, "Pro": 45, "Enterprise": 120}
PLAN_WEIGHTS = [0.55, 0.35, 0.10]
UPGRADE_PATH = {"Basic": "Pro", "Pro": "Enterprise"}

CHANNELS = ["Organic Search", "Paid Ads", "Referral", "Content Marketing"]
CHANNEL_WEIGHTS = [0.35, 0.30, 0.15, 0.20]
COUNTRIES = ["US", "UK", "DE", "IN", "CA"]
COUNTRY_WEIGHTS = [0.40, 0.15, 0.15, 0.20, 0.10]

ENGAGEMENT_TIERS = ["low", "medium", "high"]
ENGAGEMENT_WEIGHTS = [0.30, 0.45, 0.25]
# Average logins per active month, by engagement tier
LOGIN_LAMBDA = {"low": 0.6, "medium": 3.5, "high": 8.0}

# Monthly churn hazard (probability of canceling in a given active month),
# by engagement tier. This is the ground-truth "churn driver" the project
# is meant to uncover in Day 8's analysis.
BASE_HAZARD = {"low": 0.16, "medium": 0.05, "high": 0.015}
# Plan tier modifies the hazard (higher-tier customers are stickier)
PLAN_HAZARD_MULT = {"Basic": 1.2, "Pro": 1.0, "Enterprise": 0.5}
# Small chance an active user upgrades to the next tier in a given month
UPGRADE_PROB = 0.02


def random_dates(start, end, n):
    span = (end - start).days
    offsets = rng.integers(0, span, size=n)
    return [start + timedelta(days=int(o)) for o in offsets]


def month_add(d, n):
    """Add n calendar months to date d, clamped to end of month."""
    month = d.month - 1 + n
    year = d.year + month // 12
    month = month % 12 + 1
    day = min(d.day, 28)
    return date(year, month, day)


def generate_users():
    user_ids = np.arange(1, N_USERS + 1)
    signup_dates = random_dates(SIGNUP_START, SIGNUP_END, N_USERS)
    channels = rng.choice(CHANNELS, size=N_USERS, p=CHANNEL_WEIGHTS)
    countries = rng.choice(COUNTRIES, size=N_USERS, p=COUNTRY_WEIGHTS)
    initial_tiers = rng.choice(PLAN_TIERS, size=N_USERS, p=PLAN_WEIGHTS)
    engagement = rng.choice(ENGAGEMENT_TIERS, size=N_USERS, p=ENGAGEMENT_WEIGHTS)

    users = pd.DataFrame({
        "user_id": user_ids,
        "signup_date": signup_dates,
        "acquisition_channel": channels,
        "country": countries,
        "engagement_tier": engagement,  # kept for validation; not used by "downstream" SQL
        "initial_tier": initial_tiers,
    })
    return users


def simulate(users):
    """Walk each user forward month-by-month from signup, deciding churn/
    upgrade/stay-active, and emit subscription rows + login event rows."""
    subs_rows = []
    event_rows = []
    sub_id = 1
    event_id = 1

    for row in users.itertuples(index=False):
        user_id = row.user_id
        tier = row.initial_tier
        engagement = row.engagement_tier
        cursor = row.signup_date
        sub_start = row.signup_date

        while cursor <= ANALYSIS_DATE:
            month_end = min(month_add(cursor, 1) - timedelta(days=1), ANALYSIS_DATE)

            # Emit login events for this active month
            n_logins = rng.poisson(LOGIN_LAMBDA[engagement])
            if n_logins > 0:
                login_days = rng.integers(0, (month_end - cursor).days + 1, size=n_logins)
                for ld in login_days:
                    event_rows.append((event_id, user_id, "login", cursor + timedelta(days=int(ld))))
                    event_id += 1

            # Decide churn for this month
            hazard = BASE_HAZARD[engagement] * PLAN_HAZARD_MULT[tier]
            churned = rng.random() < hazard
            if churned:
                churn_date = cursor + timedelta(days=int(rng.integers(0, (month_end - cursor).days + 1)))
                subs_rows.append((sub_id, user_id, tier, PLAN_PRICE[tier], sub_start, churn_date, "canceled"))
                sub_id += 1
                break

            # Decide upgrade for this month (only if not already top tier)
            if tier in UPGRADE_PATH and rng.random() < UPGRADE_PROB:
                upgrade_date = cursor + timedelta(days=int(rng.integers(0, (month_end - cursor).days + 1)))
                subs_rows.append((sub_id, user_id, tier, PLAN_PRICE[tier], sub_start, upgrade_date, "upgraded"))
                sub_id += 1
                tier = UPGRADE_PATH[tier]
                sub_start = upgrade_date + timedelta(days=1)

            cursor = month_add(cursor, 1)

        else:
            # Loop completed without churning -> still active as of ANALYSIS_DATE
            subs_rows.append((sub_id, user_id, tier, PLAN_PRICE[tier], sub_start, None, "active"))
            sub_id += 1

    subs = pd.DataFrame(subs_rows, columns=[
        "subscription_id", "user_id", "plan_tier", "mrr_amount",
        "start_date", "end_date", "status",
    ])
    events = pd.DataFrame(event_rows, columns=["event_id", "user_id", "event_type", "event_date"])
    return subs, events


def inject_data_quality_issues(subs, events):
    """Simulate the kind of mess real production exports have."""
    subs = subs.copy()
    events = events.copy()

    # 1. Duplicate ~1% of event rows (e.g. retry-without-idempotency-key bug)
    dup_sample = events.sample(frac=0.01, random_state=SEED)
    events = pd.concat([events, dup_sample], ignore_index=True)

    # 2. Overlapping subscription periods for ~15% of users who upgraded:
    #    billing system double-charges for a few days during the transition.
    upgraders = subs[subs["status"] == "upgraded"]["user_id"].unique()
    overlap_users = rng.choice(upgraders, size=max(1, int(len(upgraders) * 0.15)), replace=False)
    for uid in overlap_users:
        user_subs = subs[subs["user_id"] == uid].sort_values("start_date")
        closed = user_subs[user_subs["status"] == "upgraded"]
        if closed.empty:
            continue
        idx = closed.index[0]
        subs.loc[idx, "end_date"] = subs.loc[idx, "end_date"] + timedelta(days=5)

    # 3. Missing event logs for ~3% of users (logging pipeline gap) even
    #    though they had an active subscription.
    all_users = subs["user_id"].unique()
    silent_users = rng.choice(all_users, size=int(len(all_users) * 0.03), replace=False)
    events = events[~events["user_id"].isin(silent_users)]

    return subs, events, len(overlap_users), len(silent_users)


def main():
    out_dir = Path(__file__).resolve().parent.parent / "data" / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)

    users = generate_users()
    subs, events = simulate(users)
    subs, events, n_overlap, n_silent = inject_data_quality_issues(subs, events)

    # users table exported without the internal helper/validation columns
    users_out = users.drop(columns=["initial_tier"])

    users_out.to_csv(out_dir / "users.csv", index=False)
    subs.to_csv(out_dir / "subscriptions.csv", index=False)
    events.to_csv(out_dir / "events.csv", index=False)

    print(f"users:         {len(users_out):>7,} rows -> {out_dir/'users.csv'}")
    print(f"subscriptions: {len(subs):>7,} rows -> {out_dir/'subscriptions.csv'}")
    print(f"events:        {len(events):>7,} rows -> {out_dir/'events.csv'}")
    print(f"\nInjected issues: overlap bug on {n_overlap} users, missing logs for {n_silent} users, "
          f"~1% duplicate event rows.")


if __name__ == "__main__":
    main()
