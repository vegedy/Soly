# JSONL-Replay zu Kafka

## Eigene Messdaten einlesen

Für aufgezeichnete Messwerte brauchst du eine JSONL-Datei im
[v1-Eingabeformat](data-contract.md#raw-measurements). Jede Zeile enthält
einen Sensor, seinen Zustand als Zeichenkette und den Messzeitpunkt.
Passe den folgenden Beispielaufruf an deine Aufzeichnung an.

- Gib mit `--input` die Datei und mit `--start` und `--end` den Zeitraum an.
  Der Endzeitpunkt selbst gehört schon zum nächsten Zeitraum.
- Ordne die Sensoren über `--profile` den Rollen deiner Anlage zu.
  Die Anlagenkennung im [Profil](../contracts/v1/examples/sensor-profile.json)
  muss mit `--installation-id` übereinstimmen.
- Bei Zeilen mit nur `entity_id`, `state` und `ts` brauchst du `--metadata`.
  Die Datei kennzeichnet die Zeilennummern der Startwerte. Enthält jede
  Zeile bereits `measurement_kind`, entfällt diese Option.

Das Beispiel endet bei Kafka. Für eine Bilanz in PostgreSQL folge dem
[manuellen Ablauf](manual-demo.md#3-energiejob-starten-und-ereignisse-senden)
und verwende für Energiejob und Replay dasselbe Profil, Topic und Zeitfenster.
Nutze für eigene Daten ein separates Topic und halte private Dateien aus
dem Repository heraus.

## Synthetisches Beispiel

Aus dem Hauptrepo startet der folgende Aufruf nur Kafka auf einem separaten
lokalen Port. Er verwendet ein eigenes Compose-Projekt mit eigenen Volumes.
Darin wird ein Topic mit einer Partition für das synthetische Beispiel angelegt.
Für weitere Versuche einen frischen Topic-Namen in beiden Befehlen verwenden.

~~~bash
export SOLY_KAFKA_PORT=19042
docker compose --env-file .env.example -p soly-replay up -d --wait kafka
docker compose --env-file .env.example -p soly-replay exec -T kafka \
  /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:19092 \
  --create --if-not-exists --topic soly-replay-demo --partitions 1 --replication-factor 1
cd ingestion
./dev.sh setup
.venv/bin/python -m soly_ingestion.replay \
  --input examples/replay/events.jsonl \
  --metadata examples/replay/metadata.json \
  --profile contracts/v1/examples/sensor-profile.json \
  --installation-id demo_001 --broker localhost:19042 --topic soly-replay-demo \
  --start 2026-10-06T11:00:00Z --end 2026-10-06T11:00:20Z \
  --speed 0 --drain-ticks 2
~~~

Bei Erfolg bestätigt Kafka sieben Nachrichten. Der Key aller Nachrichten
besteht aus den UTF-8-Bytes von `demo_001`. Die folgende Tabelle zeigt die
erwartete Reihenfolge bei diesem Beispiel.

| Typ | ts (UTC am 06.10.2026) | Entität und Zustand |
| --- | --- | --- |
| Snapshot | 10:59:57.918502Z | PV `2.629`, gültig ab 11:00:00.000000Z |
| Tick | 11:00:00.000000Z | |
| Change | 11:00:10.000000Z | Netz `-0.0100` |
| Tick | 11:00:10.000000Z | |
| Change | 11:00:10.000001Z | SoC 1 `unknown` |
| Tick | 11:00:20.000000Z | Nachlauf |
| Tick | 11:00:30.000000Z | Nachlauf |

Die letzte Eingabezeile fällt genau auf das exklusive Ende. Der Lauf
validiert die Zeile und lässt sie bei der Ausgabe aus. Die Ticks bei 20
und 30 Sekunden sind der konfigurierte Nachlauf.

Der automatisierte Broker-Test erzeugt pro Versuch eigene Topics und
vergleicht die vollständigen Nachrichten mit den erwarteten Daten. Den
folgenden Befehl aus `ingestion/` ausführen.

~~~bash
SOLY_REPLAY_TEST_BROKER=localhost:19042 ./dev.sh check
~~~

Unter Windows kann der Python-Client gegen den gleichen Broker laufen, wenn
der Port von Windows aus erreichbar ist. Nach `.\dev.ps1 setup` in
`ingestion/` die Prüfung über PowerShell starten.

~~~powershell
$env:SOLY_REPLAY_TEST_BROKER = 'localhost:19042'
.\dev.ps1 check
~~~

Bei beendetem Versuch das eigene Projekt aus dem Hauptrepo mit
`docker compose --env-file .env.example -p soly-replay down` stoppen.
Die Broker-Daten im zugehörigen Volume bleiben dabei verfügbar.

## Prüfumfang

Der Vergleich deckt den lokalen Pfad von JSONL über Ingestion bis zum Lesen
aus Kafka ab. Der Test erwartet bei Geschwindigkeit 0 und 50 dieselben
Schlüssel, kanonischen Zeitstempel, Snapshot-Grenzen, Zustandsstrings und
Ticks. Für weitere Details zu Eingaben, Laufgrenzen und Fehlerausgaben
siehe [Soly-Ingestion](https://github.com/vegedy/Soly-Ingestion/blob/e2e913db19f76ec34c929615a064ba8fbaf1e3d8/README.md).

Am 2. Dezember 2026 bestanden beide Läufe gegen den von Compose
bereitgestellten Apache Kafka 4.2.2 unter WSL2. Der Ingestion-Client lief
unter Windows mit Python 3.12.10. Kafka bestätigte je drei Messungen und vier
Ticks. Der Consumer las pro Topic exakt sieben Datensätze und bestätigte
identische Schlüssel und Payloads. Die sieben unter Windows übersprungenen
Testfälle betreffen die Unix-Entwicklungsbefehle.
