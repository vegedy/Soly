# UTC-Minutenfenster und Ergebnisvertrag v1

Der Energiejob liest den [v1-Ereignisstrom](data-contract.md) eines Kafka-Topics
und schreibt je Anlage und UTC-Minute sechs Energiemengen nach PostgreSQL.
Der [Transportjob](transport-job.md) prüft weiterhin die Rohereignisse.
Die Leistungsbilanz und die Abdeckungsregeln stehen beim [Rechenkern](energy-core.md).

Für eine vollständige Auswertung mit Beispieldaten, SQL und Sollwerten
siehe [Energieflüsse selbst prüfen](energy-demo.md). Der unten beschriebene
Jobstart allein sendet noch keine Messungen.

## Einordnung in die geplante Fensterhierarchie

[SOLY-24](https://github.com/vegedy/Soly/issues/24) integriert zunächst direkt
in UTC-Minuten, um Ereigniszeit, Fensterabschluss und PostgreSQL-UPSERTs im
Stream gemeinsam zu prüfen. Das ist ein Zwischenstand gegenüber der
Architekturreferenz des Projekts (§§ 2 und 10).

Im Zielbild integriert der Rechenkern die Messintervalle an halboffenen
10-Sekunden-Grenzen in UTC. Aus sechs abgeschlossenen 10-Sekunden-Fenstern
entsteht eine Minute. Abgeschlossene Minuten werden anschließend nach
Kalendertagen in `Europe/Berlin` aggregiert. Auf jeder Stufe werden die
additiven Energiemengen und Abdeckungsdauern summiert und Qualitätsgründe
fortgeführt. Die Hierarchie muss dieselbe zeitgewichtete Integration abbilden.
Für historische 10-Sekunden-Werte ist ein Replay der ursprünglichen
Messereignisse erforderlich. Die gespeicherten Minutenwerte enthalten keine
Aufteilung auf die sechs Teilfenster.

## Start im lokalen Stack

Im Hauptrepo mit den gepinnten Submodulen und Docker für Linux amd64 ausführen.
Die drei TaskManager-Slots reichen für ein Topic mit bis zu drei Partitionen.
Für größere Topics vor dem Stack-Start entsprechend mehr Slots konfigurieren.

```bash
export SOLY_KAFKA_TOPIC=soly-energy-demo SOLY_KAFKA_PARTITIONS=1 SOLY_TASK_SLOTS=3
./dev.sh stack-up --env-file .env.example --project-name soly-energy
docker compose --env-file .env.example -p soly-energy exec -T postgres sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" psql -X -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' \
  < docker/energy-windows-v1.sql
docker compose --env-file .env.example -p soly-energy cp \
  contracts/v1/examples/sensor-profile.json jobmanager:/tmp/energy-profile.json
docker compose --env-file .env.example -p soly-energy exec -T jobmanager \
  /opt/flink/bin/flink run --detached --python /opt/soly/submit_energy_job.py \
  --topic "$SOLY_KAFKA_TOPIC" --group-id soly-energy-demo \
  --profile /tmp/energy-profile.json --evaluation-id demo-run-001 \
  --start 2026-10-06T11:00:00Z --end 2026-10-06T11:01:00Z
```

Der JobManager liest `SOLY_ENERGY_JDBC_URL`, `SOLY_ENERGY_JDBC_USER` und
`SOLY_ENERGY_JDBC_PASSWORD` aus seiner Umgebung. `--broker` ist standardmäßig
`kafka:19092`. Auf dem Host verwendet der Replay-Producer den veröffentlichten
Kafka-Port. `--profile` darf je Anlage einmal angegeben werden. Pro Lauf sind
Topic, Profile, Partitionszahl und Auswertungsgrenzen fest. Kafka-Partitionen
haben jeweils einen eigenen Watermark-Subtask. Der Job erzeugt Fenster für
konfigurierte Anlagen ab ihrem ersten akzeptierten Ereignis, einschließlich
Ticks für Anlagen ohne Messungen. Die Fenster reichen vom Auswertungsbeginn
bis zum Auswertungsende, jeweils geschnitten an den UTC-Minutenkanten.

## Fortschritt und begrenzter Nachlauf

Die Ereigniszeit einer Messung ist `ts` für Änderungen und `valid_from` für
Snapshots. Der Job integriert mit exakten Mikrosekunden. Für Flink verwendet er
Millisekunden durch Abrunden. Eine Watermark schließt den gesamten zugehörigen
Millisekunden-Bucket. Fenster enden frühestens, wenn die Watermark den auf die
nächste Millisekunde aufgerundeten Endzeitpunkt erreicht. Gleichzeitig gültige
Änderungen werden gruppiert und atomar angewendet.

Der Operator-Takt beträgt standardmäßig 200 ms (`--watermark-interval-ms`).
Jede aktive Partition erzeugt die Watermark aus ihrem höchsten effektiven
Zeitpunkt minus 30.000 ms (`--disorder-ms`) minus 1 ms. Am Fensteroperator
gilt das Minimum der aktiven Partitionen. Nach 60.000 ms ohne gültige Ereignisse
(`--idle-timeout-ms`) gibt die jeweilige Partition den Fortschritt frei.
Idle und Ticks liefern Zeitinformation. Eine Verfügbarkeitsaussage zur Quelle
ist damit nicht verbunden.

Für einen Replay auf allen belegten Partitionen ausreichend Ticks einplanen.
Bei einem Ende auf dem 10-Sekunden-Raster erreicht `--drain-ticks 5` den
Zeitpunkt Ende + 40 s. Erfolg anschließend über `currentInputWatermark` am
Flink-Operator **Energy UTC windows** und die erwarteten Zeilen in PostgreSQL
bestätigen. Der Pipeline-Test prüft diese beiden Signale mit einem Timeout.
Verspätete Messungen erscheinen im TaskManager-Log als `SOLY_ENERGY_LATE`
mit Kafka-Position und Feldpfad und zählen in `late_measurements`.
`SOLY_ENERGY_REJECT` protokolliert Strukturfehler und unbekannte Zuordnungen
mit den Zählern `rejected_records` und `unmapped_records`.

## Ergebnisvertrag v1

Die [DDL](../docker/energy-windows-v1.sql) definiert die Tabelle
`soly_energy_windows_v1`. Der Primärschlüssel ist
`(evaluation_id, installation_id, window_start_us, metric)`. Anlage und Lauf
sind unabhängig. `installation_id` enthält genau die UTF-8-Bytes des v1-Keys.
Zeitspalten mit Suffix `_us` sind ganzzahlige Mikrosekunden seit 1970-01-01 UTC.
Fenster-, Auswertungs- und tatsächlich ausgewertete Grenzen sind halboffen.
`result_version` ist 1.

- `metric` ist `house`, `pv`, `grid_import`, `grid_export`,
  `battery_charge` oder `battery_discharge`.
- `valid_us`, `missing_us`, `invalid_us` und `conflict_us` ergeben zusammen
  die ausgewertete Dauer. `quality_reasons` enthält ein JSON-Array sortierter
  Objekte mit `reason` und `role`. Ein Befund ohne Sensorrolle hat `role: null`.
- `covered_energy_wh` enthält bei gültiger Dauer die Energie über genau diese
  Dauer und ist bei null gültigen Mikrosekunden `NULL`.
- `energy_wh` ist bei 60 gültigen Sekunden in einer ganzen UTC-Minute gesetzt.
  Ein angeschnittenes Fenster trägt `partial_window = true` und gegebenenfalls
  seine Teilsumme. Eine tatsächlich gemessene Nullleistung ergibt 0 Wh.
- Beide Energiespalten verwenden Wh und `numeric(38,12)`. Die Übertragung
  rundet auf zwölf Nachkommastellen zur geraden Nachbarziffer bei Gleichstand.
  Ein Ergebnis jenseits der darstellbaren Größe meldet einen Jobfehler.
  Die absolute Prüftoleranz beträgt 10⁻¹² Wh.

```sql
SELECT encode(installation_id, 'hex') AS installation_key,
       to_timestamp(window_start_us / 1000000.0) AT TIME ZONE 'UTC' AS minute_utc,
       partial_window, energy_wh, covered_energy_wh, valid_us, missing_us,
       invalid_us, conflict_us, quality_reasons
FROM soly_energy_windows_v1
WHERE evaluation_id = 'demo-run-001' AND metric = 'house'
ORDER BY installation_id, window_start_us;
```

## Wiederholung und Prüfung

Der Job hat At-Least-Once-Checkpoints alle zehn Sekunden und speichert offene
Gruppen, Sensorzustände und den Fensterfortschritt im Flink-State. Der
JDBC-Connector ersetzt vorhandene Ergebnisspalten per Primärschlüssel.
Für unabhängige Auswertungen neue Kennungen wählen. Dieselbe Kennung ist für
eine Wiederholung derselben Auswertung mit gleichen Eingaben und gleichen
Parametern vorgesehen. Frische Wiedergabe ohne State kann nach einer anderen
Ankunftsreihenfolge oder Idle-Phase anders entscheiden, welche Daten verspätet
sind. Ein Recovery aus einem Checkpoint und eine durchgängige
Exactly-Once-Garantie sind mit dem UPSERT-Test nicht nachgewiesen.

Der isolierte Test `./dev.sh stack-check-pipeline` nutzt den regulären
JSONL-Replay, zwei aktive Partitionen und eine leere Partition. Er prüft
10 Wh Hausenergie für 900 W PV + 300 W Netzbezug − 600 W Batterieladung, die
weiteren Energiemengen, Teilfenster, Qualitätsfälle, Verspätung und den erneuten
Schreibvorgang mit neuer Consumer-Gruppe. Die Pipeline-CI wiederholt ihn und
prüft die Bereinigung auch nach der bestehenden Unterbrechungsprobe.
