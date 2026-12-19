-- Seconds are exact. A partial sum never substitutes for the full minute.
SELECT convert_from(installation_id, 'UTF8') AS installation,
       to_timestamp(window_start_us / 1000000.0) AT TIME ZONE 'UTC' AS minute_utc,
       metric, trim_scale(energy_wh) AS energy_wh,
       trim_scale(covered_energy_wh) AS covered_wh, partial_window,
       trim_scale(valid_us / 1000000.0) AS valid_s,
       trim_scale(missing_us / 1000000.0) AS missing_s,
       trim_scale(invalid_us / 1000000.0) AS invalid_s,
       trim_scale(conflict_us / 1000000.0) AS conflict_s,
       quality_reasons
FROM soly_energy_windows_v1
WHERE evaluation_id = :'evaluation_id'
ORDER BY installation_id, window_start_us, metric;
