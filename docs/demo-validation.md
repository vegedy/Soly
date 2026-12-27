# Prüfprotokoll zur Energieauswertung

## Mittag und Abend (SOLY-43)

Am 27. Dezember 2026 lief `./dev.sh stack-demo` unter WSL2 mit Python 3.12.16,
Docker Engine 29.1.3 und Compose 5.8.0. Der lokale SOLY-43-Stand basiert auf
Soly `0647be6` und verwendet den gemergten Simulator-Commit `f7a614a`.
Der Lauf verwendete vorhandene Docker-Layer und das hashgeprüfte Linux-Wheel
für die Ingestion.

| Prüfung | Beobachtung |
| --- | --- |
| Kafka-Replay | Alle 3.627 Ereignisse bestätigt, davon 16 Messungen und 3.611 Ticks. |
| `minutes.sql` | Zwei Zeilen für `demo_001` am 21. August 2026 um 10:00 und 20:00 UTC. Beide zeigen `complete_metrics = 6`. |
| `coverage.sql` | Zwölf Detailzeilen mit je `valid_s = 60`, auch für 0 Wh. Alle übrigen Dauern waren 0 und die Qualitätsgründe leer. |
| Automatische Bereinigung | `\q` beendete die Sitzung. Der Stack entfernte seine Container, Volumes, sein Netzwerk und sein temporäres Image-Tag. |
| [Manueller Ablauf](manual-demo.md) | Ein separates Compose-Projekt bestätigte alle 3.627 Ereignisse und lieferte dieselben zwei Minuten und zwölf Detailzeilen. Anschließend wurden die Testressourcen entfernt. |

| MESZ | UTC | Haus (Wh) | PV (Wh) | Bezug (Wh) | Einspeisung (Wh) | Ladung (Wh) | Entladung (Wh) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 12:00 | 10:00 | 10 | 60 | 0 | 10 | 40 | 0 |
| 22:00 | 20:00 | 10 | 0 | 0 | 0 | 0 | 10 |

Für die [Minutenansicht](assets/screenshots/day-night-minutes.png) und
die [Datenabdeckung](assets/screenshots/day-night-coverage.png) wurden beide
SQL-Dateien bei einem erneuten Lauf von `stack-demo` unter denselben
Bedingungen ausgeführt. Die PNGs zeigen die aufgezeichnete `psql`-Ausgabe.
Der Replay bestätigte erneut 3.627 Ereignisse. Nach `\q` wurde das
temporäre Projekt automatisch entfernt.

Eine lokale Chrome-Vorschau mit hellem und dunklem GitHub-Hintergrund zeigte
beide Motive. Bei reduzierter Bewegung lud das `picture`-Element die
Standbilder. Die animierten SVGs blenden ihre bewegten Markierungen auch
beim direkten Öffnen mit dieser Einstellung aus.

`dev.ps1 check` bestand unter Windows mit 146 erfolgreichen und acht
plattformbedingt übersprungenen Tests. Ruff und mypy bestanden ebenfalls.
`dev.ps1 check-integration` bestand mit 20 erfolgreichen Tests.
Das Simulator-Submodul bestand `dev.ps1 check` mit 48 erfolgreichen und
sieben plattformbedingt übersprungenen Tests sowie Ruff und mypy.

### Quickstart aus frischem rekursivem Checkout

Am 27. Dezember 2026 wurde [Soly `8aa4afa`](https://github.com/vegedy/Soly/commit/8aa4afa579e41b9e89900c1954e33fc94bbc2073)
direkt von GitHub über HTTPS in ein neues Verzeichnis mit Leerzeichen geklont.
`git submodule update --init --recursive` lud über die HTTPS-Umleitung aus dem
[Quickstart](energy-demo.md#soly-laden) die festgeschriebenen Commits
`e2e913d` (Ingestion), `8049afb` (Processing) und `f7a614a` (Simulator).
Der Checkout war vor und nach dem Test sauber.

- `./dev.sh stack-demo` lief in WSL2 auf x86_64 mit Python 3.12.16,
  Docker Engine 29.1.3 und Compose 5.8.0. Der Lauf nutzte vorhandene
  Docker-Layer und das hashgeprüfte Linux-Wheel für Ingestion außerhalb
  des Checkouts.
- Der Replay bestätigte alle 3.627 Ereignisse. Beide SQL-Dateien wurden
  in derselben `psql`-Sitzung ausgeführt. Die zwei Minutenzeilen und
  zwölf Detailzeilen stimmten mit der Tabelle oben überein. Je Minute
  waren sechs Kennzahlen vollständig und alle hatten 60 gültige Sekunden.
- Für die 599 Zwischenminuten ergab eine zusätzliche SQL-Abfrage 3.594
  Kennzahlen mit je 0 Wh und 60 gültigen Sekunden.
- Nach `\q` endete der Quickstart mit Status 0. Die anschließende Prüfung
  in Docker fand für dieses Projekt weder Container noch Volumes, Netzwerk
  oder temporäres Image-Tag.
- Aus demselben Checkout liefen unter Windows auch die Hauptrepo-Prüfungen
  mit Python 3.12.10. 146 Tests bestanden, acht wurden plattformbedingt
  übersprungen, und Ruff sowie mypy bestanden. Die Integrationsprüfung
  bestätigte alle 20 Tests.

## Frühere Prüfungen (SOLY-35 und SOLY-34)

Am 19. Dezember 2026 wurde der [Programmstand `dfb1203`](https://github.com/vegedy/Soly/commit/dfb1203fd3d8f95631f2ca3b9189d78ebff216a3)
in einem separaten Checkout mit den drei festgeschriebenen Submodulen geprüft.
Die damalige [Anleitung](https://github.com/vegedy/Soly/blob/0647be62c44d39361778658333396ad1ec92e584/docs/energy-demo.md)
und dieses Protokoll dokumentieren den Lauf nachträglich.

## Umgebung

- Git über HTTPS unter Windows, einschließlich rekursiver Submodulinitialisierung.
- Docker-Läufe in WSL2 auf x86_64 mit Python 3.12.16, Docker Engine 29.1.3 und Compose 5.8.0. Docker standen 20 logische CPUs und rund 15,5 GiB RAM zur Verfügung.
- Für die Installation in WSL2 wurden lokal zwischengespeicherte Wheels mit den Hashes der Locks und vorhandene Docker-Layer genutzt. Ein vollständiger Download aller Abhängigkeiten über WSL2 wurde dabei nicht geprüft.

## Kleine Auswertung

| Prüfung | Beobachtung |
| --- | --- |
| Automatische Demo | Alle 41 Ereignisse bestätigt. In einer interaktiven `psql`-Sitzung beide SQL-Dateien ausgeführt und mit `\q` beendet. Das isolierte Projekt wurde entfernt. |
| [Manuelle Schritte](https://github.com/vegedy/Soly/blob/0647be62c44d39361778658333396ad1ec92e584/docs/manual-demo.md) | Die drei Bilanzen und die 18 Detailzeilen stimmten einzeln mit der interaktiven Ausgabe überein. Nach `stack-down` blieben beide Projektvolumes erhalten. Der anschließende gezielte Reset entfernte sie. |
| Beispielminute 00:02 UTC | 20 Wh Netzbezug, je 10 Wh Ladung und Hausverbrauch. PV, Einspeisung und Entladung jeweils 0 Wh. Alle sechs Werte hatten 60 gültige Sekunden. |
| Datenlücke | In einer separaten SQL-Transaktion den Hauswert auf 30 gültige und 30 fehlende Sekunden gesetzt. Die Übersicht zeigte `NULL` für das Haus und fünf vollständige Werte. Die Detailabfrage zeigte 5 Wh für die gültige Zeit. Die Transaktion wurde zurückgerollt. |

Der Lückentest prüft die Darstellung bereits gespeicherter Werte. Der separate
[Pipeline-Test](transport-job.md#ende-zu-ende-test) mit `./dev.sh stack-check-pipeline`
bestätigte den Transport bis PostgreSQL, 10 Wh Hausverbrauch im Mischfall,
die Qualitätsfälle, Teilfenster, verspätete Daten und das erneute Schreiben
derselben Ergebnisse per UPSERT. Der isolierte Stack wurde entfernt.

## Eine Million Messwertänderungen

Der [Millionenlauf](million-measurements.md) mit `./dev.sh stack-check-million`
und dem Standard-Seed 42 schloss mit `Million check passed` ab. PostgreSQL
bestätigte die erwartete Energie und 100 % Datenabdeckung für alle sechs
Kennzahlen in jeder der 200.001 Minuten.

| Prüfgröße | Ergebnis |
| --- | ---: |
| Messwertänderungen | 1.000.000 |
| Startwerte | 8 |
| Ticks inklusive Nachlauf | 1.200.011 |
| Rohereignisse insgesamt | 2.200.019 |
| Ergebniszeilen | 1.200.006 |
| Watermark am Energieoperator | 1.779.225.669.999 ms |

Die Auswertungs-ID war `million-9f793b83c8634ea0a072f1258e048ef5`.
Vom Replay-Start bis zum Ende der PostgreSQL-Prüfung vergingen 731,230 s
(1.367,56 Änderungen/s). Die kleinen Prüfungen liefen zeitweise parallel.
Die Dauer beschreibt diesen Lauf. Die Umgebung wurde automatisch entfernt.

## Ergänzende Prüfungen

| Umgebung | `check` | `check-integration` |
| --- | --- | --- |
| Windows, Python 3.12.10, `dev.ps1` | 142 bestanden, 8 übersprungen | 20 bestanden |
| WSL2, Python 3.12.16, `dev.sh` | 140 bestanden, 10 übersprungen | 20 bestanden |

Die Abhängigkeitsprüfung, Ruff und mypy bestanden in beiden Umgebungen.

Ein Abbruchtest auf dem vorherigen Stand `833e41a` löste nach der Registrierung
des TaskManagers ein SIGINT aus. Der Quickstart endete mit Code 130.
Für das Demo-Projekt blieben keine Container, Netzwerke oder Volumes zurück.


## Bildnachweis für die Dokumentation

Für SOLY-39 wurde `stack-demo` erneut am Stand `dfb1203` in einem frischen
lokalen Klon unter WSL2 mit den festgeschriebenen Submodulen ausgeführt.
Das Ingestion-Wheel und die Docker-Buildschichten kamen aus dem lokalen Cache.
Die Aufnahmen zeigen die interaktive Ausgabe von [minutes.sql](../sql/minutes.sql)
mit [drei Minuten](assets/screenshots/minutes.png) und [coverage.sql](../sql/coverage.sql)
mit [18 vollständigen Detailzeilen](assets/screenshots/coverage.png).
Der oben dokumentierte Millionenlauf gehört zum ursprünglichen Prüfstand.
