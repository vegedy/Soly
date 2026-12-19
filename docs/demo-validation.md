# Prüfprotokoll zur Energieauswertung

Am 19. Dezember 2026 wurde der [Programmstand `dfb1203`](https://github.com/vegedy/Soly/commit/dfb1203fd3d8f95631f2ca3b9189d78ebff216a3)
in einem separaten Checkout mit den drei festgeschriebenen Submodulen geprüft.
Die [Anleitung](energy-demo.md) und dieses Protokoll dokumentieren den Lauf nachträglich.

## Umgebung

- Git über HTTPS unter Windows, einschließlich rekursiver Submodulinitialisierung.
- Docker-Läufe in WSL2 auf x86_64 mit Python 3.12.16, Docker Engine 29.1.3 und Compose 5.8.0. Docker standen 20 logische CPUs und rund 15,5 GiB RAM zur Verfügung.
- Für die Installation in WSL2 wurden lokal zwischengespeicherte Wheels mit den Hashes der Locks und vorhandene Docker-Layer genutzt. Ein vollständiger Download aller Abhängigkeiten über WSL2 wurde dabei nicht geprüft.

## Kleine Auswertung

| Prüfung | Beobachtung |
| --- | --- |
| [Quickstart](energy-demo.md#quickstart) | Alle 41 Ereignisse bestätigt. In einer interaktiven `psql`-Sitzung beide SQL-Dateien ausgeführt und mit `\q` beendet. Das isolierte Projekt wurde entfernt. |
| [Manuelle Schritte](manual-demo.md) | Die drei Bilanzen und die 18 Detailzeilen stimmten einzeln mit der interaktiven Ausgabe überein. Nach `stack-down` blieben beide Projektvolumes erhalten. Der anschließende gezielte Reset entfernte sie. |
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
