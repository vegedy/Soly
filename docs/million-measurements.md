# Eine Million Messungen lokal prüfen

Im Soly-Hauptverzeichnis unter Linux oder WSL2 ausführen. Docker und Python
müssen in derselben Umgebung verfügbar sein.

```bash
./dev.sh stack-check-million
```

Unter PowerShell mit Docker Desktop und Linux-Containern gilt folgender Aufruf.

```powershell
.\dev.ps1 stack-check-million
```

Wenn Docker nur in WSL2 läuft, kannst du aus PowerShell im Soly-Verzeichnis
`wsl ./dev.sh stack-check-million` verwenden.

Voraussetzungen sind Python 3.12 mit `venv`, Git, die sauberen, auf die
gespeicherten Commits gesetzten Submodule und die
[Docker-Voraussetzungen des lokalen Stacks](local-infrastructure.md).
Der erste Lauf braucht Zugriff auf die gelockten Pakete und Images oder
einen passenden lokalen Cache. Ein laufender Soly-Stack ist nicht erforderlich.

Der Befehl erzeugt die JSONL-Datei und richtet die Replay-Abhängigkeiten
in einem temporären Verzeichnis ein. Er baut Processing aus dem geprüften
Git-Index und startet ein eigenes Compose-Projekt mit freien Loopback-Ports,
eigenen Volumes und einem neuen Topic mit einer Partition. Der Transport-
und der Energiejob lesen dasselbe Topic in getrennten Consumer-Gruppen.
Jeder Lauf erhält eine eigene Auswertungs-ID. Sobald beide Jobs laufen,
startet der [Replay](jsonl-replay.md) mit `--speed 0 --drain-ticks 5`.

## Ergebnis lesen

Während der Verarbeitung zeigt die Konsole den höchsten gespeicherten
Kafka-Offset plus eins, die letzte sichtbare Minute, die Zahl der Kennzahlen
der Schlussminute und die Watermark in Millisekunden. Diese Fortschrittswerte
können zeitlich auseinanderliegen. Für Erfolg müssen alle Prüfungen bestehen.

| Prüfung | Sollwert |
| --- | ---: |
| Änderungen in PostgreSQL für das Topic | 1.000.000 |
| Snapshots | 8 |
| Ticks inklusive Nachlauf | 1.200.011 |
| Rohdaten insgesamt | 2.200.019 |
| UTC-Minuten einschließlich Startminute | 200.001 |
| Ergebniszeilen für die Auswertungs-ID | 1.200.006 |
| Gültige Zeit je Kennzahl und Minute | 60.000.000 µs |

Der [Simulator](https://github.com/vegedy/Soly-Simulator/blob/bc3e97f461aa82c23deab15ca90b02ae5f373c36/README.md) startet am 01.01.2026 um 00:00 UTC
mit acht Snapshots. Je fünf Änderungen eröffnen eine weitere Minute.
Das exklusive Ende ist der 19.05.2026 um 21:21 UTC. Der letzte Tick liegt
40 Sekunden später. Der Lauf liest über die Flink-REST-API das Minimum von
`currentInputWatermark` am Operator `Energy UTC windows`. Es muss mindestens
`1779225660000` erreichen. Die fünf zusätzlichen Ticks verlängern den
Auswertungszeitraum nicht.

### Energie je Minute

Pro Minutenpaar zieht der Simulator mit dem angegebenen Seed eine
Batterieleistung von 600, 900 oder 1200 W. Das entspricht **B** = 10, 15
oder 20 Wh in einer Minute. Die Prüfung erzeugt diese Referenzfolge aus
dem Seed unabhängig von den Flink-Ergebnissen. Die letzte Minute steht allein.

| Minute ab Start | Haus | PV | Netzbezug | Einspeisung | Laden | Entladen |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gerade, ab Minute 0 (Wh) | 10 | 0 | 10 + B | 0 | B | 0 |
| Ungerade (Wh) | 10 | 20 | 0 | 10 + B | 0 | B |

Die [SQL-Prüfung](../docker/check-million.sql) vergleicht beide Wh-Spalten,
Anlage, Intervall, volle Abdeckung und leere Qualitätsgründe pro Zeile.
Der [Tabellenschlüssel und die Constraints](../docker/energy-windows-v1.sql)
begrenzen jede UTC-Minute auf sechs verschiedene Kennzahlen je Anlage und
Auswertung. Zusammen mit den geprüften Grenzen und der exakten Zeilenzahl
weist das auch die Vollständigkeit nach.

## Zeitmessung und Fehler

Der Abschlussbericht nennt Commit (mit `-dirty` bei lokalen Änderungen), Seed,
Topic, Auswertungs-ID, Host, Python und Docker-Umgebung. Die monotone Uhr
läuft vom Start des Replay-Prozesses bis zum Abschluss beider PostgreSQL-Prüfungen
einschließlich der Wartezeit auf die Watermark. Der Durchsatz ist 1.000.000
Änderungen geteilt durch diese Sekunden. Erzeugung, Build, Stack- und Jobstart
sowie Bereinigung liegen außerhalb der Messung.

`--seed` (Standard 42) steuert die Messwerte. `--timeout` begrenzt das
Messintervall in Sekunden (Standard 3600). Mit diesem Aufruf sind bis zu
zwei Stunden für die Messung erlaubt.

```bash
./dev.sh stack-check-million --seed 7 --timeout 7200
```

Bei Timeout, falschen oder fehlenden Werten endet der Befehl mit Fehlercode 1.
Die Diagnose enthält den betroffenen Prüfschritt, je nach Fehler Fortschritt
oder Soll-/Ist-Werte sowie verfügbare Compose- und Flink-Diagnosen.
Strg+C führt zu Exitcode 130. Der Befehl räumt auch im Fehlerfall das eigene
Projekt samt Volumes, temporärem Image-Tag und Eingabedatei auf. Bei einem
Abbruch des Prozesses von außen können Ressourcen zurückbleiben. Die Konsole
nennt den Projektnamen beim Start.

Der Lastlauf ist manuell. Der [kleine Pipeline-Test](transport-job.md#ende-zu-ende-test)
bleibt der CI-Test. Der Lauf prüft weder Recovery noch Skalierung.

## Lokaler Prüflauf am 18.12.2026

Der Lauf mit Seed 42 auf dem Arbeitsstand `18b0a17-dirty` vor dem Review-Commit
erreichte alle Sollwerte der Tabelle. PostgreSQL bestätigte volle Abdeckung
und beide Wh-Werte für alle 1.200.006 Zeilen. Die Watermark erreichte
`1779225669999` ms. Das Messintervall dauerte 970,852 s, entsprechend
1.030,02 Änderungen/s. Die kleinen Pipeline-Proben liefen zeitweise parallel.
Der Wert beschreibt diesen einzelnen Lauf.

- Umgebung WSL2 x86_64, Python 3.12.16, Docker Engine 29.1.3, Compose 5.8.0,
  20 logische CPUs, 16.598.794.240 Byte RAM für Docker.
- Topic `soly-pipeline-5b3147522e664ce49baeb4d260b801a3`
- Auswertungs-ID `million-10103ee8d76542659e5a8f27ad5423ad`

Ein separater Aufruf mit `--timeout 1` brach während des Replays mit
Exitcode 1 ab, gab die Diagnose aus und entfernte sein Compose-Projekt.
Bei einer Wiederholung des kleinen Tests unter Last kamen zwei Messungen
zu spät. Der Test wartet jetzt vor dem Nachlauf der zweiten Partition
auf die Watermark der ersten. Beide anschließenden Durchläufe bestanden
mit unveränderten Sollwerten.
