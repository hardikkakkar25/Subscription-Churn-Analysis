-- ============================================================================
-- 03_mau_mrr.sql
-- Monthly Active Users (MAU) and Monthly Recurring Revenue (MRR), side by
-- side, for every month in the dataset.
--
-- These are two DIFFERENT kinds of metric and it's a common beginner mix-up
-- to treat them as interchangeable:
--   - MAU is a USAGE metric: how many distinct users logged in during the
--     month (from the events table). It answers "is the product being used?"
--   - Active subscribers / MRR are BILLING metrics: how many people are
--     currently paying, and how much (from the subscriptions table). They
--     answer "is the business being paid?"
-- A product can have healthy usage and declining revenue (bad pricing/plan
-- fit), or the reverse (usage collapsing while paid seats haven't been
-- cancelled yet -- a leading indicator of churn about to happen). Tracking
-- both, side by side, is what makes this useful.
--
-- Analysis window is hardcoded to match the synthetic dataset's date range
-- (signups start 2024-06, data pulled as of 2026-08-19). In a production
-- system this would be parameterized off MIN/MAX dates or a date dimension
-- table instead of literals.
-- ============================================================================

WITH RECURSIVE month_spine(month_start) AS (
    SELECT '2024-06-01'
    UNION ALL
    SELECT date(month_start, '+1 month')
    FROM month_spine
    WHERE month_start < '2026-08-01'
),

active_subscribers AS (
    -- A subscription row "covers" a month if it was active at any point
    -- during that month. status doesn't matter here -- 'active', 'canceled'
    -- and 'upgraded' rows all represent real periods of paying customers,
    -- they just differ in how the row eventually ended.
    SELECT
        m.month_start,
        COUNT(*)               AS active_subscribers,
        ROUND(SUM(s.mrr_amount), 2) AS mrr
    FROM month_spine m
    JOIN subscriptions s
      ON s.start_date <= date(m.month_start, '+1 month', '-1 day')
     AND (s.end_date IS NULL OR s.end_date >= m.month_start)
    GROUP BY m.month_start
),

monthly_active_users AS (
    SELECT
        m.month_start,
        COUNT(DISTINCT e.user_id) AS mau
    FROM month_spine m
    LEFT JOIN events e
      ON e.event_date >= m.month_start
     AND e.event_date <  date(m.month_start, '+1 month')
    GROUP BY m.month_start
)

SELECT
    mau.month_start,
    mau.mau,
    asub.active_subscribers,
    asub.mrr,
    ROUND(asub.mrr / NULLIF(asub.active_subscribers, 0), 2) AS arpu   -- Average Revenue Per User
FROM monthly_active_users mau
JOIN active_subscribers asub ON asub.month_start = mau.month_start
ORDER BY mau.month_start;
