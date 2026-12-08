CREATE TABLE IF NOT EXISTS soly_energy_windows_v1 (
    evaluation_id text NOT NULL CHECK (evaluation_id <> ''),
    installation_id bytea NOT NULL CHECK (octet_length(installation_id) > 0),
    window_start_us bigint NOT NULL CHECK (window_start_us % 60000000 = 0),
    metric text NOT NULL CHECK (metric IN (
        'house', 'pv', 'grid_import', 'grid_export', 'battery_charge', 'battery_discharge'
    )),
    result_version integer NOT NULL CHECK (result_version = 1),
    evaluation_start_us bigint NOT NULL,
    evaluation_end_us bigint NOT NULL,
    window_end_us bigint NOT NULL CHECK (window_end_us = window_start_us + 60000000),
    evaluated_start_us bigint NOT NULL,
    evaluated_end_us bigint NOT NULL,
    partial_window boolean NOT NULL,
    covered_energy_wh numeric(38,12),
    energy_wh numeric(38,12),
    valid_us bigint NOT NULL CHECK (valid_us >= 0),
    missing_us bigint NOT NULL CHECK (missing_us >= 0),
    invalid_us bigint NOT NULL CHECK (invalid_us >= 0),
    conflict_us bigint NOT NULL CHECK (conflict_us >= 0),
    quality_reasons text NOT NULL CHECK (jsonb_typeof(quality_reasons::jsonb) = 'array'),
    PRIMARY KEY (evaluation_id, installation_id, window_start_us, metric),
    CHECK (evaluated_start_us = greatest(window_start_us, evaluation_start_us)),
    CHECK (evaluated_end_us = least(window_end_us, evaluation_end_us)),
    CHECK (evaluated_end_us > evaluated_start_us),
    CHECK (partial_window = (evaluated_end_us - evaluated_start_us <> 60000000)),
    CHECK (valid_us + missing_us + invalid_us + conflict_us
           = evaluated_end_us - evaluated_start_us),
    CHECK ((covered_energy_wh IS NULL) = (valid_us = 0)),
    CHECK (energy_wh IS NOT DISTINCT FROM CASE
        WHEN NOT partial_window AND valid_us = 60000000 THEN covered_energy_wh
    END)
);
