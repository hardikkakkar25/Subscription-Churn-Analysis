-- ============================================================================
-- 02_data_cleaning.sql
-- Populates the clean tables (users, subscriptions, events) from the raw
-- tables (raw_users, raw_subscriptions, raw_events), fixing three real
-- data-quality problems along the way. Each fix is a technique you'll use
-- constantly in production analytics work.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- users: no known issues in this source, load as-is.
-- ----------------------------------------------------------------------------
INSERT INTO users (user_id, signup_date, acquisition_channel, country, engagement_tier)
SELECT user_id, signup_date, acquisition_channel, country, engagement_tier
FROM raw_users;

-- ----------------------------------------------------------------------------
-- events: PROBLEM -- a retried write occasionally re-inserted the exact same
-- row (same event_id), so a handful of logins got recorded twice.
--
-- FIX: ROW_NUMBER() partitioned by event_id keeps only the first occurrence
-- of each row that shares a primary key.
--
-- IMPORTANT -- what we did NOT do: dedupe on the natural key
-- (user_id, event_type, event_date) instead. That looks reasonable but is
-- wrong here: event_date has day-level granularity only, so a genuinely
-- active user logging in twice in the same day is indistinguishable from a
-- true duplicate. Tried that first and it silently deleted ~14,000 real
-- rows (11% of the table) -- a good reminder to check *why* two rows match
-- before deciding they're duplicates, and that a coarse timestamp is often
-- the root cause, not the dedup logic itself.
-- ----------------------------------------------------------------------------
INSERT INTO events (event_id, user_id, event_type, event_date)
SELECT event_id, user_id, event_type, event_date
FROM (
    SELECT
        event_id, user_id, event_type, event_date,
        ROW_NUMBER() OVER (
            PARTITION BY event_id
            ORDER BY event_id
        ) AS rn
    FROM raw_events
)
WHERE rn = 1;

-- ----------------------------------------------------------------------------
-- subscriptions: PROBLEM -- a billing-system bug occasionally left the OLD
-- subscription row's end_date a few days AFTER the new (upgraded) row's
-- start_date, so a user appears to hold two overlapping "active" plans at
-- once (double-billing risk, and it would double-count MRR if left as-is).
--
-- FIX: LEAD() looks ahead to each user's next subscription row (ordered by
-- start_date). Whenever the current row's end_date reaches or passes that
-- next row's start_date, we clamp end_date to the day before the next
-- subscription began -- i.e. periods can never overlap for the same user.
-- ----------------------------------------------------------------------------
INSERT INTO subscriptions (subscription_id, user_id, plan_tier, mrr_amount, start_date, end_date, status)
SELECT
    subscription_id,
    user_id,
    plan_tier,
    mrr_amount,
    start_date,
    CASE
        WHEN end_date IS NOT NULL
             AND next_start IS NOT NULL
             AND end_date >= next_start
        THEN date(next_start, '-1 day')
        ELSE end_date
    END AS end_date,
    status
FROM (
    SELECT
        subscription_id, user_id, plan_tier, mrr_amount, start_date, end_date, status,
        LEAD(start_date) OVER (PARTITION BY user_id ORDER BY start_date) AS next_start
    FROM raw_subscriptions
);

-- ----------------------------------------------------------------------------
-- NOT auto-fixed: some users have an active subscription but zero login
-- events (a gap in the event-logging pipeline, not a data-entry error).
-- You cannot honestly invent logins that never happened -- so instead of
-- silently patching this, we flag it as a QA view. Any "logins per user"
-- metric should be read with this caveat, and it's a legitimate finding to
-- report to the engineering team, not something SQL should paper over.
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS qa_missing_engagement_data;
CREATE VIEW qa_missing_engagement_data AS
SELECT u.user_id, u.signup_date, s.plan_tier, s.status
FROM users u
JOIN subscriptions s ON s.user_id = u.user_id AND s.status = 'active'
LEFT JOIN events e ON e.user_id = u.user_id
WHERE e.event_id IS NULL;
