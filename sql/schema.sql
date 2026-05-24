-- pm-efficiency storage schema.
-- Raw pulls land here; bucketing/aggregation is done in SQL (see sql/*.sql).
-- Re-running is idempotent: all writes are INSERT OR REPLACE on natural keys.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- One row per discovered market on either platform. `raw_json` keeps the full
-- API object so nothing is lost; the promoted columns are for joins/filters.
CREATE TABLE IF NOT EXISTS market (
    platform     TEXT NOT NULL,            -- 'kalshi' | 'polymarket'
    native_id    TEXT NOT NULL,            -- kalshi ticker | polymarket market id
    event_id     TEXT,                     -- kalshi event_ticker | polymarket event id
    title        TEXT,
    slug         TEXT,
    league       TEXT,                      -- normalized: NBA/NFL/MLB/NHL/EPL/... (nullable)
    home_team    TEXT,                      -- normalized team code (nullable)
    away_team    TEXT,
    outcome_team TEXT,                      -- which team "YES" resolves for (moneyline)
    market_type  TEXT,                      -- 'moneyline' | 'spread' | 'total' | 'other'
    line         REAL,                       -- spread margin / total points (nullable)
    line_team    TEXT,                       -- canonical team the spread line refers to
    game_time    INTEGER,                   -- unix seconds, scheduled start (nullable)
    close_time   INTEGER,                   -- unix seconds
    status       TEXT,                      -- open/closed/settled/...
    result       TEXT,                      -- resolved outcome (nullable until settled)
    -- For Polymarket, the CLOB token id used to pull price history (YES side).
    price_ref    TEXT,
    raw_json     TEXT NOT NULL,
    fetched_at   INTEGER NOT NULL,
    PRIMARY KEY (platform, native_id)
);

CREATE INDEX IF NOT EXISTS idx_market_league_game ON market(league, game_time);
CREATE INDEX IF NOT EXISTS idx_market_status ON market(platform, status);

-- Time series of prices. `market_ref` is the platform's price key
-- (kalshi ticker | polymarket CLOB token id). Price normalized to 0-1.
CREATE TABLE IF NOT EXISTS price_point (
    platform      TEXT NOT NULL,
    market_ref    TEXT NOT NULL,
    ts            INTEGER NOT NULL,         -- unix seconds, candle/observation end
    price         REAL,                     -- 0-1 probability (mid/close)
    yes_bid       REAL,                     -- 0-1 (kalshi only; nullable)
    yes_ask       REAL,
    volume        REAL,
    open_interest REAL,
    source        TEXT NOT NULL,            -- 'kalshi_candlestick' | 'poly_prices_history'
    PRIMARY KEY (platform, market_ref, ts, source)
);

CREATE INDEX IF NOT EXISTS idx_price_ref_ts ON price_point(market_ref, ts);

-- High-confidence matched pairs produced by the matcher, for analysis + audit.
-- Each row is ONE binary-outcome equivalence: the Kalshi YES side and the
-- Polymarket token resolve YES on the SAME real-world condition (same team
-- winning / same team covering the same margin / Over the same total). The
-- two price series are therefore directly comparable as P(same event).
CREATE TABLE IF NOT EXISTS matched_pair (
    pair_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    league         TEXT,
    game_date      TEXT,                    -- ISO date (game day, UTC)
    market_type    TEXT NOT NULL,           -- moneyline | spread | total
    line           REAL,                    -- spread margin / total (null for moneyline)
    side_label     TEXT,                    -- human-readable canonical YES condition
    kalshi_ticker  TEXT NOT NULL,           -- Kalshi market (the YES side used)
    kalshi_outcome TEXT,                    -- Kalshi yes_sub_title
    kalshi_ref     TEXT NOT NULL,           -- Kalshi price key (ticker)
    poly_market_id TEXT NOT NULL,
    poly_slug      TEXT,
    poly_outcome   TEXT,                    -- Polymarket outcome label used
    poly_ref       TEXT NOT NULL,           -- CLOB token id for that outcome
    confidence     REAL NOT NULL,
    reason         TEXT,                    -- why it matched (audit trail)
    created_at     INTEGER NOT NULL,
    UNIQUE (kalshi_ticker, poly_market_id, side_label)
);
