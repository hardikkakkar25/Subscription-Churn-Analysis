-- ============================================================================
-- 06_churn_drivers.sql
-- Three cuts comparing cumulative churn rate across segments, to find out
-- WHO churns and WHY -- not just how much churn there is overall.
--
-- "Churned" here means the user's subscription lifecycle ended in
-- cancellation at some point (as opposed to still being active). A user who
-- upgraded plans is not counted as churned -- they're still a customer.
--
-- Each block is a separate, runnable query. analysis/visualize.py splits
-- this file on the "-- ==QUERY==" markers and runs each one independently.
-- ============================================================================

-- ==QUERY== churn_by_plan_tier
WITH user_outcome AS (
    SELECT user_id, MAX(CASE WHEN status = 'canceled' THEN 1 ELSE 0 END) AS is_churned
    FROM subscriptions
    GROUP BY user_id
),
user_initial_tier AS (
    SELECT s.user_id, s.plan_tier
    FROM subscriptions s
    WHERE s.start_date = (
        SELECT MIN(s2.start_date) FROM subscriptions s2 WHERE s2.user_id = s.user_id
    )
)
SELECT
    t.plan_tier,
    COUNT(*)                                          AS users,
    SUM(o.is_churned)                                  AS churned_users,
    ROUND(100.0 * SUM(o.is_churned) / COUNT(*), 1)     AS churn_rate_pct
FROM user_initial_tier t
JOIN user_outcome o ON o.user_id = t.user_id
GROUP BY t.plan_tier
ORDER BY churn_rate_pct DESC;

-- ==QUERY== churn_by_acquisition_channel
WITH user_outcome AS (
    SELECT user_id, MAX(CASE WHEN status = 'canceled' THEN 1 ELSE 0 END) AS is_churned
    FROM subscriptions
    GROUP BY user_id
)
SELECT
    u.acquisition_channel,
    COUNT(*)                                          AS users,
    SUM(o.is_churned)                                  AS churned_users,
    ROUND(100.0 * SUM(o.is_churned) / COUNT(*), 1)     AS churn_rate_pct
FROM users u
JOIN user_outcome o ON o.user_id = u.user_id
GROUP BY u.acquisition_channel
ORDER BY churn_rate_pct DESC;

-- ==QUERY== churn_by_month1_engagement
-- The headline finding: does how much a user engages in their FIRST month
-- predict whether they eventually churn?
WITH user_outcome AS (
    SELECT user_id, MAX(CASE WHEN status = 'canceled' THEN 1 ELSE 0 END) AS is_churned
    FROM subscriptions
    GROUP BY user_id
),
month1_logins AS (
    SELECT
        u.user_id,
        COUNT(e.event_id) AS logins_month_1
    FROM users u
    LEFT JOIN events e
      ON e.user_id = u.user_id
     AND e.event_date >= date(u.signup_date, 'start of month')
     AND e.event_date <  date(u.signup_date, 'start of month', '+1 month')
    GROUP BY u.user_id
),
engagement_bucket AS (
    SELECT
        user_id,
        CASE WHEN logins_month_1 < 2 THEN 'Low (<2 logins)' ELSE 'Healthy (2+ logins)' END AS month1_engagement
    FROM month1_logins
)
SELECT
    b.month1_engagement,
    COUNT(*)                                          AS users,
    SUM(o.is_churned)                                  AS churned_users,
    ROUND(100.0 * SUM(o.is_churned) / COUNT(*), 1)     AS churn_rate_pct
FROM engagement_bucket b
JOIN user_outcome o ON o.user_id = b.user_id
GROUP BY b.month1_engagement
ORDER BY churn_rate_pct DESC;
