# Soly

[![Verträge und Python-Prüfungen](https://github.com/vegedy/Soly/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vegedy/Soly/actions/workflows/ci.yml)
[![Pipeline bis PostgreSQL](https://github.com/vegedy/Soly/actions/workflows/pipeline.yml/badge.svg?branch=main)](https://github.com/vegedy/Soly/actions/workflows/pipeline.yml)

Soly berechnet aus Messwerten von PV-Anlage, Stromnetz und Batteriespeicher
eine Energiebilanz pro Minute. Du siehst, wie viel Strom dein Haushalt
verbraucht und ob die Messwerte für eine vollständige Bilanz ausreichen.

Soly verarbeitet zeitgestempelte Messdaten über eine Echtzeit-Datenpipeline.
Die mitgelieferte Demo verwendet reproduzierbare, synthetische Messwerte.
Reale Messdaten können über den [JSONL-Replay](docs/jsonl-replay.md#eigene-messdaten-einlesen)
eingelesen werden. Eine kontinuierliche Live-Anbindung an Home Assistant ist
als Erweiterung vorgesehen.

[Demo starten](#demo-starten) · [Architektur](docs/architecture.md) ·
[Millionenlauf](docs/million-measurements.md) · [Mitentwickeln](CONTRIBUTING.md)

## Woher kommt der Strom für mein Zuhause?

Mittags scheint die Sonne, abends ist es dunkel. Das Haus verbraucht in beiden Situationen gleich viel Energie. Doch woher kommt der Strom und wohin fließt der Überschuss?

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/diagrams/midday-still.svg">
    <img src="docs/assets/diagrams/midday.svg" width="420" alt="Mittag, 12:00 Uhr MESZ. Pfeile führen von der PV-Anlage mit 60 Wh zum Haushalt mit 10 Wh, zum Speicher mit 40 Wh und ins Netz mit 10 Wh.">
  </picture>
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/diagrams/evening-still.svg">
    <img src="docs/assets/diagrams/evening.svg" width="420" alt="Abend, 22:00 Uhr MESZ. Ein Pfeil führt vom Speicher zum Haushalt und deckt dessen Verbrauch von 10 Wh. PV-Erzeugung, Netzbezug und Einspeisung liegen bei 0 Wh.">
  </picture>
</p>

**Mittags um 12:00 Uhr MESZ** erzeugt die PV-Anlage in einer Minute **60 Wh**.
Der Haushalt verbraucht **10 Wh** direkt. Der Speicher lädt mit seiner
angenommenen Höchstleistung und nimmt **40 Wh** auf. Die übrigen **10 Wh**
fließen ins öffentliche Netz.

**Abends um 22:00 Uhr MESZ** liefert die PV-Anlage **0 Wh**. Am Stromzähler
stehen Netzbezug und Einspeisung jeweils bei **0 Wh**. Der Speicher liefert
die gesamten **10 Wh**, die das Haus in dieser Minute verbraucht.

Soly führt die Messwerte von PV-Anlage, Speicher und Netz zusammen. So lässt
sich der Hausverbrauch für beide Minuten berechnen. Die Demo zeigt die
zugehörigen SQL-Zeilen für 10:00 und 20:00 UTC. Dass der Speicher abends
zuvor gespeicherten Solarstrom liefert, gehört zur Geschichte. Die Bilanz
zeigt, wie viel Energie in der jeweiligen Minute fließt.

## Demo starten

Du brauchst Bash unter Linux oder WSL2, Git, Python 3.12 mit `venv` und Docker
für Linux amd64 mit Compose ab 2.24. Für den ersten Lauf brauchst du
Netzwerkzugriff oder bereits gespeicherte Pakete und Images.

```bash
git clone https://github.com/vegedy/Soly.git
cd Soly
git -c 'url.https://github.com/vegedy/.insteadOf=git@github.com:vegedy/' \
  submodule update --init --recursive
./dev.sh stack-demo
```

Die Demo zeigt die Mittags- und Abendminute am 21. August 2026 um 12:00 und
22:00 Uhr MESZ. Soly prüft alle zwölf Werte und öffnet den PostgreSQL-Client
im Demo-Container. Gib dort die beiden Zeilen einzeln ein.

```text
\i /tmp/minutes.sql
\i /tmp/coverage.sql
```

![psql zeigt die zwei Beispielminuten in UTC. Der Hausverbrauch beträgt jeweils 10 Wh und alle sechs Kennzahlen sind vollständig.](docs/assets/screenshots/day-night-minutes.png)

Die erste Abfrage zeigt die beiden Minuten als 10:00 und 20:00 UTC. Alle
Energiewerte stehen in Wh. `complete_metrics = 6` bedeutet, dass alle sechs Werte vorliegen.
Die zweite Abfrage zeigt für jede Kennzahl 60 gültige Sekunden.
**Mit `\q` beendest du die Sitzung und entfernst die temporäre Demo samt Daten.**

[Sollwerte](docs/energy-demo.md#sollwerte) ·
[Datenabdeckung in psql](docs/assets/screenshots/day-night-coverage.png) ·
[Minuten-SQL](sql/minutes.sql) · [Datenabdeckung](sql/coverage.sql) ·
[Manueller Ablauf mit Datenerhalt](docs/manual-demo.md)

## Wie entsteht die Bilanz?

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/diagrams/pipeline-still.svg">
  <img src="docs/assets/diagrams/pipeline.svg" alt="Vom Simulator über Ingestion und Kafka zum Flink-Energiejob und zur SQL-Abfrage in PostgreSQL">
</picture>

Die Ingestion prüft die simulierten Messwerte und sendet sie an Kafka.
Flink rechnet bis zur nächsten Änderung mit dem letzten Wert weiter. Deshalb
kann eine Minute auch ohne neue Meldung vollständig sein. In PostgreSQL
bedeutet **0 Wh**, dass in dieser Richtung keine Energie floss. Fehlt für
auch nur einen Teil der Minute ein gültiger Zustand, bleibt der betreffende
[Minutenwert `NULL`](docs/architecture.md#wann-ist-eine-zahl-belastbar).

Im [dokumentierten Lastlauf](docs/demo-validation.md#eine-million-messwertänderungen)
verarbeitete Soly **1.000.000 Messwertänderungen** einer simulierten Anlage.
Für 200.001 Minuten stimmten alle 1.200.006 Ergebniszeilen mit den Sollwerten
überein.

| Ich möchte … | Einstieg |
| --- | --- |
| die Berechnung nachrechnen | [Technische Gesamtdokumentation](docs/architecture.md) · [Rechenkern](docs/energy-core.md) |
| die Schnittstellen verstehen | [Ereignisvertrag v1](docs/data-contract.md) · [Minutenfenster](docs/energy-windows.md) |
| die Ergebnisse überprüfen | [Pipeline-Test](docs/transport-job.md#ende-zu-ende-test) · [Millionenlauf](docs/million-measurements.md) · [Prüfprotokoll](docs/demo-validation.md) |
| eigene Versuche durchführen | [Lokaler Stack](docs/local-infrastructure.md) · [JSONL-Replay](docs/jsonl-replay.md) |
| am Projekt mitarbeiten | [Entwicklungsbefehle](CONTRIBUTING.md#einrichtung-und-prüfungen) · [Git-Workflow](Soly-Issue-und-Git-Workflow.md) · [Technologieentscheidungen](Soly-Technologieentscheidungen.md) |

[MIT-Lizenz](LICENSE)
