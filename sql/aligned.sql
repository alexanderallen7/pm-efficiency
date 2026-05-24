-- Align the two platforms' price series onto common HOURLY buckets per matched
-- pair and compute the cross-platform spread. Both k_price and p_price are
-- P(same YES condition) by construction, so their absolute difference is the
-- cross-platform pricing disagreement. Only buckets where BOTH platforms have
-- an observation in the same hour are kept (contemporaneous comparison).
--
-- This is the SQL aggregation layer the project requires; downstream stats and
-- plots read straight from aligned_bucket.

DROP TABLE IF EXISTS aligned_bucket;

CREATE TABLE aligned_bucket AS
WITH kb AS (
    SELECT mp.pair_id, mp.market_type, mp.league, mp.game_date,
           (pp.ts / 3600) * 3600 AS bucket,
           pp.price AS k_price, pp.yes_bid AS k_bid, pp.yes_ask AS k_ask,
           ROW_NUMBER() OVER (PARTITION BY mp.pair_id, (pp.ts / 3600) * 3600
                              ORDER BY pp.ts DESC) AS rn
    FROM matched_pair mp
    JOIN price_point pp
      ON pp.platform = 'kalshi' AND pp.market_ref = mp.kalshi_ref
     AND pp.source = 'kalshi_candlestick'   -- hourly only; exclude Phase-2 *_1m rows
),
pb AS (
    SELECT mp.pair_id,
           (pp.ts / 3600) * 3600 AS bucket,
           pp.price AS p_price,
           ROW_NUMBER() OVER (PARTITION BY mp.pair_id, (pp.ts / 3600) * 3600
                              ORDER BY pp.ts DESC) AS rn
    FROM matched_pair mp
    JOIN price_point pp
      ON pp.platform = 'polymarket' AND pp.market_ref = mp.poly_ref
     AND pp.source = 'poly_prices_history'  -- hourly only; exclude Phase-2 *_1m rows
)
SELECT k.pair_id, k.market_type, k.league, k.game_date, k.bucket,
       k.k_price, k.k_bid, k.k_ask, p.p_price,
       ABS(k.k_price - p.p_price) AS spread,
       (k.k_ask - k.k_bid)        AS k_quote_width
FROM kb k
JOIN pb p ON k.pair_id = p.pair_id AND k.bucket = p.bucket
WHERE k.rn = 1 AND p.rn = 1;

CREATE INDEX idx_aligned_pair ON aligned_bucket(pair_id);
CREATE INDEX idx_aligned_type ON aligned_bucket(market_type);

-- Per-pair resolution time = last aligned bucket, so analysis can compute
-- hours-to-resolution without another source.
DROP TABLE IF EXISTS pair_end;
CREATE TABLE pair_end AS
SELECT pair_id, MAX(bucket) AS t_end, MIN(bucket) AS t_start, COUNT(*) AS n_buckets
FROM aligned_bucket GROUP BY pair_id;
