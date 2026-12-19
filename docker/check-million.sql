-- One reference value per pair, supplied by the verifier via psql stdin.
\set QUIET 1
CREATE TEMP TABLE reference (pair integer PRIMARY KEY, battery_wh integer NOT NULL);
COPY reference FROM STDIN;
{pairs}
\.
ANALYZE reference;

-- The v1 primary key, metric domain and aligned window bounds guarantee that
-- 6 * minutes valid rows cover every (minute, metric) exactly once.
WITH windows AS (
    SELECT *, (window_start_us - {start}) / 60000000 AS minute_no
    FROM soly_energy_windows_v1
    WHERE evaluation_id = '{evaluation}'
), expected AS (
    SELECT w.*,
        CASE metric
            WHEN 'house' THEN 10
            WHEN 'pv' THEN 20 * (minute_no % 2)
            WHEN 'grid_import' THEN (10 + battery_wh) * (1 - minute_no % 2)
            WHEN 'grid_export' THEN (10 + battery_wh) * (minute_no % 2)
            WHEN 'battery_charge' THEN battery_wh * (1 - minute_no % 2)
            WHEN 'battery_discharge' THEN battery_wh * (minute_no % 2)
        END AS expected_wh
    FROM windows w LEFT JOIN reference ON pair = minute_no / 2
), checked AS (
    SELECT *, (
        installation_id = '{installation}'::bytea
        AND evaluation_start_us = {start} AND evaluation_end_us = {end}
        AND window_start_us >= {start} AND window_end_us <= {end}
        AND NOT partial_window AND valid_us = 60000000
        AND quality_reasons::jsonb = '[]'::jsonb
        AND energy_wh = expected_wh AND covered_energy_wh = expected_wh
    ) IS TRUE AS correct
    FROM expected
)
SELECT count(*), count(*) FILTER (WHERE NOT correct),
       min(format('minute=%s metric=%s Wh=%s expected=%s valid_us=%s reasons=%s',
                  minute_no, metric, energy_wh, expected_wh, valid_us, quality_reasons))
           FILTER (WHERE NOT correct)
FROM checked;
