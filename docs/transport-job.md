# Transportjob von Kafka nach PostgreSQL

Der Flink-Job liest Messungen und Ticks aus einem Kafka-Topic, prüft den
[Ereignisvertrag v1](data-contract.md) und schreibt je gültiger Kafka-Position
eine Zeile in `soly_transport_events`. Die Tabelle dient dem technischen
Nachweis der übertragenen Daten. Rohzustände wie `unknown`, `NaN` und leere
Strings bleiben erhalten. Der dienstunabhängige [Rechenkern](energy-core.md)
beschreibt die fachliche Interpretation.

## Lokal starten und Job einreichen

Im Hauptrepo mit initialisierten Submodulen und Docker für Linux amd64 ausführen.
Unter Windows kann dafür WSL2 verwendet werden. Die Beispielports und das
Compose-Projekt isolieren diese Probe von einem laufenden Standard-Stack.

```bash
export SOLY_KAFKA_PORT=19092 SOLY_POSTGRES_PORT=15432 SOLY_FLINK_PORT=18081
./dev.sh stack-up --env-file .env.example --project-name soly-transport
docker compose --env-file .env.example -p soly-transport exec -T postgres sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" psql -X -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' \
  < docker/transport-events.sql
run_topic="soly-transport-$(date +%s)"
SOLY_KAFKA_TOPIC="$run_topic" SOLY_KAFKA_PARTITIONS=1 \
  docker compose --env-file .env.example -p soly-transport --profile tools run --rm kafka-init
docker compose --env-file .env.example -p soly-transport exec -T jobmanager \
  /opt/flink/bin/flink run --detached --python /opt/soly/submit_transport_job.py \
  --topic "$run_topic" --group-id "$run_topic"
```

Der JobManager erhält JDBC-URL, Benutzer und Passwort aus der
Compose-Konfiguration. Der Job verwendet innerhalb des Stacks `kafka:19092`.
`--broker` überschreibt diese Adresse bei Bedarf. Der Replay-Producer auf dem
Host verwendet dagegen `localhost:$SOLY_KAFKA_PORT`.

```bash
(cd ingestion && ./dev.sh setup && .venv/bin/python -m soly_ingestion.replay \
  --input examples/replay/events.jsonl --metadata examples/replay/metadata.json \
  --profile contracts/v1/examples/sensor-profile.json --installation-id demo_001 \
  --broker "localhost:$SOLY_KAFKA_PORT" --topic "$run_topic" \
  --start 2026-10-06T11:00:00Z --end 2026-10-06T11:00:20Z --speed 0 --drain-ticks 2)
docker compose --env-file .env.example -p soly-transport exec -T postgres sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" psql -X -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 "$@"' \
  sh -v topic="$run_topic" <<'SQL'
SELECT source_topic, source_partition, source_offset, event_type, ts, valid_from,
       convert_from(installation_id, 'UTF8') AS installation,
       convert_from(entity_id, 'UTF8') AS entity,
       convert_from(raw_state, 'UTF8') AS state
FROM soly_transport_events WHERE source_topic = :'topic' ORDER BY source_offset;
SQL
```

Nach dem JDBC-Flush stehen sieben Zeilen in der Tabelle. Dazu gehören die
Snapshot-Zeit `2026-10-06T10:59:57.918502Z` mit `valid_from` bei
`2026-10-06T11:00:00.000000Z` und der Zustand `unknown` mit dem Zeitstempel
`2026-10-06T11:00:10.000001Z`. Die wortgleichen UTC-Zeiten liegen als `text`
vor. Für SQL-Zeitoperationen lassen sie sich mit `ts::timestamptz` umwandeln.
Rohzustand und Kennungen liegen als `bytea` vor. Kennungen verwenden UTF-8.
Zustandsstrings werden mit UTF-8 und Pythons `surrogatepass` kodiert. Das erhält
auch NUL und isolierte, im JSON maskierte Surrogate. `encode(raw_state, 'hex')`
funktioniert für alle Zustände. `convert_from` eignet sich für UTF-8-Werte, die
PostgreSQL als Text darstellen kann, wie im synthetischen Replay.

Der Einreichungsbefehl gibt die Flink-JobID aus. Status und Fehlerinformationen
stehen in der Flink-Oberfläche unter `http://localhost:18081`. Das TaskManager-Log
enthält für verworfene Records Code, Topic, Partition, Offset und Feldpfad.
Die Metrik `rejected_records` zählt diese Verwerfungen. Ein `field=/` bezieht
sich auf den gesamten Record oder das JSON-Objekt. Zum Stoppen des Jobs dient
`docker compose --env-file .env.example -p soly-transport exec -T jobmanager /opt/flink/bin/flink cancel JOB_ID`.

## Wiederholungen und Isolation

Der modulare JDBC-Connector verwendet den PostgreSQL-UPSERT für den Primärschlüssel
aus `source_topic`, `source_partition` und `source_offset`. Flink nutzt
At-Least-Once-Checkpoints im Abstand von zehn Sekunden. Derselbe Kafka-Datensatz
kann wiederholt an PostgreSQL geschrieben werden. Der UPSERT aktualisiert die
vorhandene Zeile. Gleiche Inhalte an verschiedenen Offsets bleiben als eigene
Zeilen erhalten. Der Neustarttest liest mit neuer Consumer-Gruppe ab dem frühesten
verfügbaren Offset. Ein Recovery aus einem Checkpoint und Exactly-Once über alle
Komponenten gehen über diesen Nachweis hinaus.

Die Position gilt innerhalb eines Brokers und der Lebensdauer des Topics. Für
unabhängige Versuche einen frischen Topic-Namen verwenden und Abfragen darauf
begrenzen oder ein eigenes Compose-Projekt mit eigenen Kafka- und PostgreSQL-Volumes
verwenden. Vor Wiederverwendung eines neu angelegten Topics mit demselben Namen
den alten Job stoppen und die zugehörigen Zeilen in PostgreSQL löschen. Bei
Verwendung derselben Tabelle für einen anderen Broker ist ein eigener Datenbankstand
erforderlich. `./dev.sh stack-down --env-file .env.example --project-name soly-transport`
stoppt das Projekt mit Erhalt der Daten. Das ausdrücklich destruktive
`stack-reset --yes` löscht beide Projektvolumes.

## Ende-zu-Ende-Test

In einem frischen rekursiven Checkout mit Git, Python 3.12.x, Docker für
Linux amd64 und Docker Compose ab 2.24 genügt im Hauptrepo ein Befehl:

```bash
./dev.sh stack-check-pipeline
```

Unter Windows mit Docker Desktop und Linux-Containern lautet der Aufruf
`.\dev.ps1 stack-check-pipeline`. Unter WSL2 gilt der Unix-Aufruf. Beim ersten
Lauf werden die gesperrten Ingestion-Abhängigkeiten und Docker-Basisimages
benötigt. Der Befehl verwendet die gepinnten Submodule, richtet die
Ingestion-Umgebung ein, baut das Processing-Image lokal und wartet auf die
Compose-Dienste, den registrierten TaskManager und laufende Job-Vertices.

Die Eingabe stammt aus dem synthetischen
[`ingestion/examples/replay/events.jsonl`](../ingestion/examples/replay/events.jsonl)
mit dessen Metadata-Sidecar und v1-Sensorprofil. Die Sollsequenz in
[`scripts/check_transport.py`](../scripts/check_transport.py) enthält sieben
Ereignisse. Darunter sind ein Snapshot mit `ts = 2026-10-06T10:59:57.918502Z`
und `valid_from = 2026-10-06T11:00:00.000000Z`, der Rohzustand `-0.0100`,
der Zustand `unknown` bei `2026-10-06T11:00:10.000001Z` und vier Raster-Ticks.
Der Test liest das vollständige Replay bis zum Kafka-Partitionsende und
vergleicht jeden Key (`demo_001`), Payload, Partition und Offset. Anschließend
prüft er neun absichtlich ungültige Records und einen zusätzlichen [Präzisions-Snapshot](../scripts/check_transport.py)
mit NUL, Nicht-ASCII-Zeichen und Mikrosekunden in beiden Zeitfeldern.
In PostgreSQL müssen genau die acht gültigen Zeilen einschließlich aller
Felder und ihrer Kafka-Herkunft stehen. Falsche oder unerwartete Zeilen und
unvollständige Ergebnisse führen zum Fehler. Die Ergebnisprüfung hat ein
Timeout von 180 Sekunden und verlangt die erwarteten Flink-Diagnosen.

Jeder Aufruf erzeugt ein eigenes Compose-Projekt mit eigenen Volumes, einem
eindeutigen Topic und drei freien Loopback-Ports. Die Testkonfiguration stammt
aus `.env.example`. Ein lokaler Entwicklungsstack kann parallel weiterlaufen.
Nach Erfolg, Fehler oder behandeltem Abbruch entfernt der Befehl das eigene
Projekt samt Volumes und dem für diesen Lauf angelegten Image-Tag. Bei Fehlern
stehen Compose-Status, Container-Logs und verfügbare Flink-Jobdiagnosen in der
Ausgabe.

Die Fehlerprobe stoppt den laufenden Flink-Job vor dem Replay. Sie muss sieben
korrekte Kafka-Records bestätigen, anschließend `CANCELED` diagnostizieren und
mit Exitcode 1 enden. Danach muss das isolierte Projekt entfernt sein.

```bash
./dev.sh stack-check-pipeline --interrupt-processing
```

Der separate Job `pipeline` in [GitHub Actions](../.github/workflows/pipeline.yml)
läuft bei Pull Requests nach `main`, bei Pushes auf `main` und per manuellem
Start. Auf `ubuntu-24.04` prüft er den rekursiv ausgecheckten Hauptrepo- und
Submodule-Stand mit demselben Befehl zweimal nacheinander sowie mit der
Fehlerprobe. Er überprüft, dass die Testressourcen entfernt wurden und ein
fremdes Probevolume erhalten blieb. Das Joblimit beträgt 60 Minuten inklusive
Image-Builds. Die Laufprotokolle stehen sieben Tage als CI-Artefakt bereit.

Der Test weist den Transport synthetischer Messungen und Ticks einschließlich
Zeitpräzision bis PostgreSQL nach. Die Energie-Sollfälle laufen separat im
[Rechenkern](energy-core.md). Die Integration in Flink und die Persistenz der
Energiefenster folgen in SOLY-24.

## Transportjob in einem laufenden Stack prüfen

Den Stack wie oben starten und im Hauptrepo mit der Ingestion-Umgebung ausführen.
Das Skript verwendet pro Lauf ein neues Topic, legt die Tabelle an, reicht zwei
Flink-Jobs nacheinander ein und beendet beide wieder. Es prüft sämtliche gespeicherten
Felder über PostgreSQL, Mikrosekunden in beiden Zeitfeldern, einen Rohzustand mit
NUL und Nicht-ASCII-Zeichen sowie die Diagnosen für ungültige Records. Der zweite
Job liest die alten Positionen erneut und muss einen weiteren identischen Replay an
neuen Offsets speichern. Die Quellnachrichten und Zeilen bleiben zur Einsicht im
Testprojekt erhalten.

```bash
(cd ingestion && ./dev.sh setup)
ingestion/.venv/bin/python -m scripts.check_transport --project-name soly-transport
```

Separat die Serviceprüfungen in `processing/` über `./dev.sh check` und
`./dev.sh docker-smoke` sowie im Hauptrepo `./dev.sh check` und
`./dev.sh check-integration` ausführen.

## Lokaler Nachweis vom 2. Dezember 2026

Unter WSL2 lief die Prüfung gegen Kafka 4.2.2, Flink 2.2.1 und PostgreSQL 18.6.
Der erste eingereichte Job schrieb die sieben Replay-Ereignisse und einen
Snapshot mit Mikrosekunden in beiden Zeitfeldern sowie NUL und Umlauten im
Rohzustand. Der zweite Job las dieselben Positionen erneut und schrieb sieben
weitere Replay-Ereignisse an neuen Offsets. Die erwarteten acht beziehungsweise
15 Zeilen und alle neun Diagnosen je Lauf stimmten.

Diese Prüfung wurde in einem frischen rekursiven Checkout des Hauptrepo-Entwurfs
mit dem dort über `stack-up` gebauten Processing-Image wiederholt. Beide
Transportläufe und der isolierte Connector-Smoke-Test bestanden. Im
Processing-Service bestanden 82 Tests sowie pip check, Ruff und mypy. Im frischen
Hauptrepo-Checkout bestanden 128 Tests und alle 20 Submodulprüfungen. Ein
Windows-spezifischer Test wurde unter Linux übersprungen.
