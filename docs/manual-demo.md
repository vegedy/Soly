# Zwei Beispielminuten vom Messwert bis zur SQL-Abfrage

Dieser Weg erzeugt dieselben Werte wie der [Quickstart](energy-demo.md).
Du startest jede Komponente selbst und kannst die Datenbank mehrmals abfragen.
Nutze den [rekursiven Checkout](energy-demo.md#soly-laden) und
führe die Schritte im Hauptverzeichnis in derselben Bash aus. Öffne dafür
eine eigene Shell, damit die Portvariablen nur für dieses Beispiel gelten.

## 1. Messwerte erzeugen

Eine temporäre Python-Umgebung hält die Abhängigkeiten von deinen
Entwicklungsumgebungen getrennt. Wähle im Simulator das Szenario für Mittag
und Abend am 21. August 2026.

```bash
work=$(mktemp -d)
python3.12 -m venv "$work/venv"
py="$work/venv/bin/python"
"$py" -m pip install --only-binary=:all: --require-hashes -r ingestion/requirements/runtime.txt
(cd simulator/src && "$py" -m soly_simulator \
  --scenario day-night --output "$work/demo.jsonl")
wc -l "$work/demo.jsonl"
```

Die Datei enthält 16 Zeilen. Acht Startwerte gelten ab 10:00 UTC (12:00 MESZ).
Um 10:01 UTC enden die Mittagsflüsse. Um 20:00 UTC (22:00 MESZ) liefert
der Speicher Strom für das Haus.

## 2. Isolierte Umgebung starten

Die lokalen Ports 19092, 15432 und 18081 müssen frei sein. Bei Bedarf vor
dem Start anpassen. Notiere den ausgegebenen Projektnamen für den Stopp.
Die Funktionen `dc` und `db` binden die folgenden Aufrufe an dieses Projekt.
Der SQL-Client läuft direkt im PostgreSQL-Container.

```bash
project="soly-demo-$(date +%s)"
echo "$project"
export SOLY_KAFKA_PORT=19092 SOLY_POSTGRES_PORT=15432 SOLY_FLINK_PORT=18081
export SOLY_KAFKA_TOPIC="$project" SOLY_KAFKA_PARTITIONS=1 SOLY_TASK_SLOTS=3
dc() { docker compose --env-file .env.example -p "$project" "$@"; }
db() {
  dc exec -T postgres sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"' \
    sh -v ON_ERROR_STOP=1 -v evaluation_id=soly-demo -P null=NULL "$@"
}
./dev.sh stack-up --env-file .env.example --project-name "$project"
db < docker/energy-windows-v1.sql
```

Nach der Registrierung des TaskManagers legt die [Tabellendefinition](../docker/energy-windows-v1.sql)
die Ergebnistabelle an. Bei einem Fehler den [Stopp](#5-umgebung-stoppen)
für genau dieses Projekt ausführen, bevor du mit einem neuen Namen beginnst.

## 3. Energiejob starten und Ereignisse senden

Der [Flink-Job](energy-windows.md) nutzt das Sensorprofil für `demo_001`.
Das Ende des Zeitraums ist exklusiv. Der Job schreibt pro Minute und Kennzahl
eine Zeile unter der Auswertungs-ID `soly-demo`.

```bash
profile=contracts/v1/examples/sensor-profile.json
start=2026-08-21T10:00:00Z
evening=2026-08-21T20:00:00Z
end=2026-08-21T20:01:00Z
dc cp "$profile" jobmanager:/tmp/demo.json
dc exec -T jobmanager /opt/flink/bin/flink run --detached \
  --python /opt/soly/submit_energy_job.py \
  --topic "$SOLY_KAFKA_TOPIC" --group-id "$project-energy" \
  --profile /tmp/demo.json --evaluation-id soly-demo \
  --start "$start" --end "$end"
```

Sobald Flink die Job-ID meldet, die erzeugte Datei über die Ingestion an
Kafka senden. Die fünf zusätzlichen Ticks lassen Flink die letzte Minute
abschließen. Sie erweitern den Auswertungszeitraum nicht.

```bash
PYTHONPATH=ingestion/src "$py" -m soly_ingestion.replay \
  --input "$work/demo.jsonl" --profile "$profile" --installation-id demo_001 \
  --broker "127.0.0.1:$SOLY_KAFKA_PORT" --topic "$SOLY_KAFKA_TOPIC" \
  --start "$start" --end "$end" --speed 0 --drain-ticks 5
```

Erwartet werden 3627 bestätigte Ereignisse, davon 16 Messungen und 3611 Ticks.
Die Bestätigung von Kafka geht dem Schreiben nach PostgreSQL voraus.

## 4. Ergebnis abfragen

```bash
db -v minute_starts="$start,$evening" < sql/minutes.sql
db -v minute_starts="$start,$evening" < sql/coverage.sql
```

Falls noch Zeilen fehlen, beide Abfragen nach einigen Sekunden wiederholen.
Vergleiche die zwei Minuten und zwölf Einzelwerte mit den [Sollwerten](energy-demo.md#sollwerte).
Ohne `minute_starts` zeigen beide Abfragen alle Minuten der Auswertung.
In dieser Shell kannst du auch eigene Abfragen an `db` übergeben.

```bash
db -c 'SELECT evaluation_id, count(*) FROM soly_energy_windows_v1 GROUP BY evaluation_id'
```

Der [Ergebnisvertrag](energy-windows.md#ergebnisvertrag-v1) erklärt Zeitgrenzen
und Qualitätsspalten. Bleibt die Tabelle leer, prüfe den Job unter
[localhost:18081](http://localhost:18081) und die Logs mit
`dc logs --tail 50 taskmanager`. Bei geändertem Flink-Port die Adresse anpassen.

## 5. Umgebung stoppen

```bash
./dev.sh stack-down --env-file .env.example --project-name "$project"
```

Der Stopp erhält die Volumes. Ist die Shell bereits geschlossen, setze
`project` zuerst wieder auf den notierten Namen. Für einen unabhängigen
Durchlauf mit einem neuen Projekt bei Schritt 1 beginnen.

<details>
<summary>Optional die Daten der manuellen Demo löschen</summary>

Die Testdatei und die Python-Umgebung liegen unter `$work` im temporären
Verzeichnis. Der [Reset](local-infrastructure.md#bereitschaft-topics-und-datenerhalt)
löscht die Kafka- und PostgreSQL-Volumes des angegebenen Docker-Projekts.
Prüfe mit `echo "$project"`, dass der Name mit dem aus Schritt 2 übereinstimmt.
Führe den Reset nur aus, wenn du diese Daten nicht mehr brauchst.

```bash
./dev.sh stack-reset --yes --env-file .env.example --project-name "${project:?Projektname fehlt}"
```

</details>
