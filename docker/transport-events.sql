CREATE TABLE IF NOT EXISTS soly_transport_events (
    source_topic text NOT NULL,
    source_partition integer NOT NULL CHECK (source_partition >= 0),
    source_offset bigint NOT NULL CHECK (source_offset >= 0),
    schema_version integer NOT NULL CHECK (schema_version = 1),
    event_type text NOT NULL,
    installation_id bytea NOT NULL,
    ts text NOT NULL,
    entity_id bytea,
    raw_state bytea,
    measurement_kind text,
    valid_from text,
    PRIMARY KEY (source_topic, source_partition, source_offset),
    CHECK ((
        (event_type = 'tick' AND entity_id IS NULL AND raw_state IS NULL
             AND measurement_kind IS NULL AND valid_from IS NULL)
        OR
        (event_type = 'measurement' AND entity_id IS NOT NULL AND raw_state IS NOT NULL
             AND ((measurement_kind = 'change' AND valid_from IS NULL)
                  OR (measurement_kind = 'snapshot' AND valid_from IS NOT NULL)))
    ) IS TRUE)
);
