-- psql: set evaluation_id with -v or \set. NULL means no complete minute.
SELECT convert_from(installation_id, 'UTF8') AS installation,
       to_timestamp(window_start_us / 1000000.0) AT TIME ZONE 'UTC' AS minute_utc,
       trim_scale(max(energy_wh) FILTER (WHERE metric = 'house')) AS house_wh,
       trim_scale(max(energy_wh) FILTER (WHERE metric = 'pv')) AS pv_wh,
       trim_scale(max(energy_wh) FILTER (WHERE metric = 'grid_import')) AS import_wh,
       trim_scale(max(energy_wh) FILTER (WHERE metric = 'grid_export')) AS export_wh,
       trim_scale(max(energy_wh) FILTER (WHERE metric = 'battery_charge')) AS charge_wh,
       trim_scale(max(energy_wh) FILTER (WHERE metric = 'battery_discharge')) AS discharge_wh,
       count(energy_wh) AS complete_metrics
FROM soly_energy_windows_v1
WHERE evaluation_id = :'evaluation_id'
-- Optional comma-separated ISO 8601 minute starts with explicit offsets.
\if :{?minute_starts}
  AND window_start_us IN (
      SELECT extract(epoch FROM minute_start) * 1000000
      FROM unnest(string_to_array(:'minute_starts', ',')::timestamptz[]) AS minute_start
  )
\endif
GROUP BY installation_id, window_start_us
ORDER BY installation_id, window_start_us;
