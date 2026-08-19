-- ============================================================================
-- 01_schema.sql
-- Defines the CLEAN table structures the analysis will actually query.
--
-- The pipeline (see scripts/build_database.py) loads data/raw/*.csv into
-- "raw_*" tables as-is (messy, unvalidated). This file creates the clean
-- destination tables; 02_data_cleaning.sql populates them from raw_*.
--
-- Separating "raw" from "clean" is a standard ELT pattern: land the data
-- exactly as the source system gave it to you, then transform it in a
-- traceable, re-runnable way. If a cleaning rule turns out to be wrong,
-- you fix the SQL and re-run -- you never have to re-pull the source data.
-- ============================================================================

DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS subscriptions;
DROP TABLE IF EXISTS events;

CREATE TABLE users (
    user_id             INTEGER PRIMARY KEY,
    signup_date         TEXT NOT NULL,      -- ISO date 'YYYY-MM-DD'
    acquisition_channel TEXT NOT NULL,
    country             TEXT NOT NULL,
    engagement_tier     TEXT NOT NULL       -- low / medium / high (ground-truth label, kept for teaching/validation)
);

CREATE TABLE subscriptions (
    subscription_id INTEGER PRIMARY KEY,
    user_id         INTEGER NOT NULL REFERENCES users(user_id),
    plan_tier       TEXT NOT NULL CHECK (plan_tier IN ('Basic', 'Pro', 'Enterprise')),
    mrr_amount      REAL NOT NULL,
    start_date      TEXT NOT NULL,
    end_date        TEXT,                   -- NULL while the subscription is still active
    status          TEXT NOT NULL CHECK (status IN ('active', 'canceled', 'upgraded'))
);

CREATE TABLE events (
    event_id   INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    event_type TEXT NOT NULL,               -- currently only 'login'
    event_date TEXT NOT NULL
);

CREATE INDEX idx_subscriptions_user   ON subscriptions(user_id);
CREATE INDEX idx_subscriptions_status ON subscriptions(status);
CREATE INDEX idx_events_user          ON events(user_id);
CREATE INDEX idx_events_date          ON events(event_date);
