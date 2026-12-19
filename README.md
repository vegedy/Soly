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

## Warum wechselt das Haus von Einspeisung zu Netzbezug?

In diesen zwei simulierten Minuten verbraucht das Haus jeweils **10 Wh**.
Trotzdem wechselt am Stromzähler die Richtung.

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/diagrams/export-still.svg">
    <img src="docs/assets/diagrams/export.svg" width="395" alt="00:01 UTC. 20 Wh Solarstrom und 20 Wh aus der Batterie versorgen das Haus mit 10 Wh. 30 Wh fließen ins Netz.">
  </picture>
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/diagrams/import-still.svg">
    <img src="docs/assets/diagrams/import.svg" width="395" alt="00:02 UTC. Ohne Solarstrom bezieht das Haus 20 Wh aus dem Netz. Je 10 Wh gehen an Haushalt und Batterie.">
  </picture>
</p>

**00:01 UTC** · PV-Anlage und Batterie liefern zusammen 40 Wh. Nach dem
Hausverbrauch bleiben 30 Wh für die Einspeisung.

**00:02 UTC** · Die PV-Anlage liefert keinen Strom mehr. Der Speicher lädt
jetzt aus dem Netz. Deshalb zeigt der Zähler mit 20 Wh das Doppelte des
Hausverbrauchs an.

Wenn PV und Netz gleichzeitig liefern, bleibt die Herkunft des Ladestroms
mit diesen Messwerten [teilweise offen](docs/energy-demo.md#sollwerte).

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

Der Simulator erzeugt drei Minuten mit festen Ausgangswerten. Soly prüft
alle 18 Ergebnisse und öffnet den PostgreSQL-Client im Demo-Container.
Gib dort die beiden Zeilen einzeln ein.

```text
\i /tmp/minutes.sql
\i /tmp/coverage.sql
```

![SQL-Ergebnis für demo_001. In allen drei Minuten beträgt der Hausverbrauch 10 Wh und alle sechs Kennzahlen sind vollständig.](docs/assets/screenshots/minutes.png)

Die zweite und dritte Zeile entsprechen den beiden Illustrationen. Alle Energiewerte
stehen in Wh. `complete_metrics = 6` bedeutet, dass alle sechs Werte vorliegen.
Die zweite Abfrage zeigt für jede Kennzahl 60 gültige Sekunden.
**Mit `\q` beendest du die Sitzung und entfernst die temporäre Demo samt Daten.**

[SQL-Ausgabe vergrößern](docs/assets/screenshots/minutes.png) ·
[Geprüfter Stand und Sollwerte](docs/energy-demo.md) ·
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
