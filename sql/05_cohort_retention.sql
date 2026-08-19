-- ============================================================================
-- 05_cohort_retention.sql
-- Cohort retention matrix: group users by their SIGNUP month, then for each
-- cohort track what % of them are still active N months later.
--
-- This is the classic "triangle" table used to spot exactly when users drop
-- off (e.g. everyone loses ~15% in month 1, but the January 2025 cohort
-- specifically craters at month 3 -- that's a signal something changed for
-- that cohort, like a pricing change or a bad release).
--
-- Output is "long" format (one row per cohort x months_since_signup); the
-- pivot into a wide matrix for the heatmap happens in analysis/visualize.py,
-- because pivoting is what pandas is for -- SQL is for producing the
-- correctly-aggregated rows.
-- ============================================================================

WITH RECURSIVE month_spine(month_start) AS (
    SELECT '2024-06-01'
    UNION ALL
    SELECT date(month_start, '+1 month')
    FROM month_spine
    WHERE month_start < '2026-08-01'
),

user_cohort AS (
    SELECT user_id, date(signup_date, 'start of month') AS cohort_month
    FROM users
),

cohort_sizes AS (
    SELECT cohort_month, COUNT(*) AS cohort_size
    FROM user_cohort
    GROUP BY cohort_month
),

user_month_active AS (
    SELECT
        uc.user_id,
        uc.cohort_month,
        CAST(
            (STRFTIME('%Y', m.month_start) - STRFTIME('%Y', uc.cohort_month)) * 12
            + (STRFTIME('%m', m.month_start) - STRFTIME('%m', uc.cohort_month))
        AS INTEGER) AS months_since_signup,
        -- "active" = covered ANY part of the month, not just the 1st -- otherwise
        -- a user who signed up on, say, the 15th would look inactive in their
        -- own signup month (months_since_signup = 0), which understates month-0
        -- retention. Same convention as active_subscribers in 03_mau_mrr.sql.
        MAX(CASE
            WHEN s.start_date <= date(m.month_start, '+1 month', '-1 day')
             AND (s.end_date IS NULL OR s.end_date >= m.month_start)
            THEN 1 ELSE 0
        END) AS is_active
    FROM user_cohort uc
    JOIN month_spine m ON m.month_start >= uc.cohort_month
    LEFT JOIN subscriptions s ON s.user_id = uc.user_id
    GROUP BY uc.user_id, uc.cohort_month, m.month_start
)

SELECT
    uma.cohort_month,
    cs.cohort_size,
    uma.months_since_signup,
    SUM(uma.is_active)                                     AS retained_users,
    ROUND(100.0 * SUM(uma.is_active) / cs.cohort_size, 1)  AS retention_pct
FROM user_month_active uma
JOIN cohort_sizes cs ON cs.cohort_month = uma.cohort_month
WHERE uma.months_since_signup BETWEEN 0 AND 12
GROUP BY uma.cohort_month, uma.months_since_signup
ORDER BY uma.cohort_month, uma.months_since_signup;
