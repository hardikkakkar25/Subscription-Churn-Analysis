-- ============================================================================
-- 04_churn_window_functions.sql
-- Month-over-month LOGO CHURN RATE, computed with LAG().
--
-- Logo churn rate = customers lost during the month / customers you had at
-- the start of the month. It's the cleanest churn definition because it
-- isn't distorted by new signups the way a raw "active user count" is: a
-- month can gain 200 new customers and still be hemorrhaging existing ones.
--
-- The technique: build a per-user, per-month "was this user active?" flag,
-- then use LAG() to pull each user's PREVIOUS month's flag onto the same
-- row. A user churned in a given month exactly when last month's flag was
-- 1 (active) and this month's flag is 0 (inactive). That per-user signal is
-- then aggregated up to a monthly rate.
-- ============================================================================

WITH RECURSIVE month_spine(month_start) AS (
    SELECT '2024-06-01'
    UNION ALL
    SELECT date(month_start, '+1 month')
    FROM month_spine
    WHERE month_start < '2026-08-01'
),

user_month_status AS (
    -- 1 if the user had a subscription covering the start of that month, else 0
    SELECT
        u.user_id,
        m.month_start,
        MAX(CASE
            WHEN s.start_date <= m.month_start
             AND (s.end_date IS NULL OR s.end_date >= m.month_start)
            THEN 1 ELSE 0
        END) AS is_active
    FROM users u
    CROSS JOIN month_spine m
    LEFT JOIN subscriptions s ON s.user_id = u.user_id
    GROUP BY u.user_id, m.month_start
),

user_month_transitions AS (
    SELECT
        user_id,
        month_start,
        is_active,
        LAG(is_active) OVER (PARTITION BY user_id ORDER BY month_start) AS was_active_last_month
    FROM user_month_status
)

SELECT
    month_start,
    SUM(CASE WHEN was_active_last_month = 1 THEN 1 ELSE 0 END) AS active_at_start_of_month,
    SUM(CASE WHEN was_active_last_month = 1 AND is_active = 0 THEN 1 ELSE 0 END) AS churned_this_month,
    ROUND(
        100.0 * SUM(CASE WHEN was_active_last_month = 1 AND is_active = 0 THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN was_active_last_month = 1 THEN 1 ELSE 0 END), 0)
    , 2) AS logo_churn_rate_pct
FROM user_month_transitions
WHERE was_active_last_month IS NOT NULL   -- exclude each user's signup month (no "last month" to compare to)
GROUP BY month_start
ORDER BY month_start;
