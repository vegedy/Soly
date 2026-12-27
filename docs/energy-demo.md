# Energieflüsse selbst prüfen

Der Haushalt verbraucht mittags und abends jeweils 10 Wh. Mittags liefert
die PV-Anlage die Energie, abends der Speicher. Mit zwei SQL-Abfragen prüfst
du die Energiebilanz und Datenabdeckung der beiden Beispielminuten.

**[Quickstart](#quickstart) · [Sollwerte](#sollwerte) · [Pipeline und Lasttest](#pipeline-und-lasttest) · [Manueller Weg](manual-demo.md)**

## Quickstart

Verwende Bash mit Git, Python 3.12 samt `venv` und Docker für Linux amd64
mit Compose ab 2.24. Unter Windows mit Docker in WSL2 die Demo dort starten.
Für die erste Ausführung brauchst du Netzwerkzugriff oder die passenden
Pakete und Images im Cache. Als [Richtwert](local-infrastructure.md#voraussetzungen)
gelten 4 CPU-Kerne, 8 GiB RAM und 20 GiB freier Speicher für Docker.

### Soly laden

Die Submodule verwenden SSH. Die temporäre Git-Option im Beispiel lädt sie
über HTTPS und ändert keine globale Einstellung.

```bash
git clone https://github.com/vegedy/Soly.git
cd Soly
git -c 'url.https://github.com/vegedy/.insteadOf=git@github.com:vegedy/' \
  submodule update --init --recursive
git submodule status
```

Die drei Zeilen für `ingestion`, `processing` und `simulator` müssen mit
einem Leerzeichen beginnen. Bei einem bereits passenden, sauberen Checkout
direkt im Hauptverzeichnis fortfahren. Nach einem Wechsel von Windows nach
WSL2 die Befehle im selben Verzeichnis ausführen.

### Demo starten

```bash
./dev.sh stack-demo
```

Der Befehl erzeugt acht Startwerte und acht Änderungen. Er startet Kafka,
Flink und PostgreSQL in einem eigenen Compose-Projekt mit freien lokalen
Ports. Nach dem Replay prüft er die beiden Beispielminuten und öffnet
`psql` mit der Auswertungs-ID `soly-demo`. Die Sitzung bleibt für eigene
Abfragen offen. Beide SQL-Dateien sind auf die Beispielminuten eingestellt.
[Prüfprotokoll zum Tag- und Nachtlauf](demo-validation.md#mittag-und-abend-soly-43)

Am SQL-Prompt die folgenden Zeilen einzeln eingeben. Die erste zeigt die
Energiebilanz, die zweite die Datenqualität jeder Kennzahl.

```text
\i /tmp/minutes.sql
\i /tmp/coverage.sql
```

**Beenden mit `\q`.** Damit endet die SQL-Sitzung und die Demo entfernt
ihre eigenen Container, Volumes und das temporäre Image-Tag. Warte auf
`Removed isolated Compose project …`. Für mehrere Sitzungen eignet sich
der [manuelle Weg mit Datenerhalt](manual-demo.md).

### Falls der Start scheitert

- **Submodule fehlen.** Prüfe mit `git submodule status` die drei Einträge.
  Ein Minuszeichen bedeutet, dass die Initialisierung fehlt. Der
  [Checkout über HTTPS](#soly-laden) funktioniert ohne SSH-Schlüssel.
- **Docker ist nicht erreichbar.** Prüfe mit `docker info` und
  `docker compose version` in derselben Shell, in der du die Demo startest.
- **HTTP-Fehler bei der lokalen Flink-Abfrage.** Wenn ein Proxy gesetzt ist,
  prüfe, ob `localhost` und `127.0.0.1` in `NO_PROXY` ausgenommen sind.
  Ein erfolgreicher Download allein bestätigt noch keinen lokalen Zugriff.

## Sollwerte

Anlage `demo_001`, 21. August 2026. Jede Zeile umfasst eine volle Minute.
Alle Energiemengen stehen in Wh.

| MESZ | UTC | Haus | PV | Netzbezug | Einspeisung | Laden | Entladen |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 12:00 | 10:00 | 10 | 60 | 0 | 10 | 40 | 0 |
| 22:00 | 20:00 | 10 | 0 | 0 | 0 | 0 | 10 |

![Die Minutenabfrage zeigt für 10:00 und 20:00 UTC je 10 Wh Hausverbrauch und sechs vollständige Kennzahlen.](assets/screenshots/day-night-minutes.png)

`import_wh` und `export_wh` beziehen
sich auf das Netz, `charge_wh` und `discharge_wh` auf die Batterie.

**Mittags** liefert die PV-Anlage 60 Wh. Nach 10 Wh für das Haus und 40 Wh
für die Speicherladung bleiben 10 Wh für das Netz. **Abends** liefert
der Speicher die gesamten 10 Wh für das Haus.

Um 12:01 Uhr MESZ setzt das Szenario die Leistungswerte auf null. Diese
synthetische Pause endet um 22:00 Uhr. Mit `\unset minute_starts` kannst du
auch die Zwischenminuten abfragen.

### Weitere technische Prüffälle

**Laden aus dem Netz.** Die Minute ab 00:02 UTC aus der früheren Demo
liefert bei 0 Wh PV ein Beispiel für Netzladung. Aus 1.200 W Netzbezug
werden in einer Minute 20 Wh. Davon gehen 10 Wh in den Speicher
(600 W × 1/60 h) und 10 Wh ins Haus. Einspeisung und Entladung
betragen je 0 Wh. Der Lauf ist separat [dokumentiert](demo-validation.md#kleine-auswertung).

**Wenn PV und Netz gleichzeitig liefern.** Im separaten Pipeline-Test
ergeben 900 W PV + 300 W Netzbezug − 600 W Ladung ebenfalls 600 W
Hausleistung. In einer Minute sind das 15 Wh PV, 5 Wh Bezug, 10 Wh Ladung
und 10 Wh Hausverbrauch. Wie viel der 5 Wh Netzbezug in die Batterie floss,
ist ohne weitere Messung oder Zuordnungsregel offen. Die Bilanz erlaubt
hier jeden Anteil zwischen 0 und 5 Wh.

### Vollständigkeit und Datenlücken

[minutes.sql](../sql/minutes.sql) gruppiert innerhalb einer Auswertung
nach Anlage und Minute. `complete_metrics = 6` bedeutet, dass alle sechs
Minutenwerte vorliegen. [coverage.sql](../sql/coverage.sql) zeigt hier zwölf
Zeilen mit je 60 gültigen Sekunden und leeren Qualitätsgründen.
`valid_s = 60` beschreibt die Gültigkeit der Zustände über die ganze Minute.
Auch ohne neue Meldung [gilt der letzte Zustand weiter](architecture.md#wann-ist-eine-zahl-belastbar).
Ob ein Sensor noch erreichbar ist, zeigt die Abfrage nicht.

<details>
<summary>Die zwölf Detailzeilen in psql ansehen</summary>

[![Datenabdeckung für Mittag und Abend. Alle zwölf Kennzahlen haben 60 gültige, null fehlende, null ungültige und null konfliktbehaftete Sekunden.](assets/screenshots/day-night-coverage.png)](assets/screenshots/day-night-coverage.png)

</details>

| Anzeige | Bedeutung |
| --- | --- |
| `energy_wh = 0` | Die ganze Minute ist gültig. In dieser Richtung floss keine Energie. |
| `energy_wh IS NULL` | Es fehlt ein vollständiger Minutenwert. Ein angeschnittenes Fenster zählt ebenfalls als unvollständig. |
| `covered_wh` | Energie nur für die gültige Zeit. Ohne gültige Dauer bleibt auch diese Spalte `NULL`. |

Bei Lücken die Spalten `valid_s`, `missing_s`, `invalid_s`, `conflict_s`,
`partial_window` und `quality_reasons` prüfen. Eine komplett fehlende Zeile
erzeugt keinen eigenen Diagnoseeintrag. Deshalb auch die erwarteten Minuten
und Zeilenzahlen prüfen. Für eine andere Auswertung in derselben Datenbank
mit `\set evaluation_id andere_id` die ID wechseln und die Abfragen erneut
ausführen. Details stehen im [Ergebnisvertrag](energy-windows.md#ergebnisvertrag-v1).

## Pipeline und Lasttest

Führe die Prüfungen nach Verlassen von `psql` im Hauptverzeichnis
nacheinander aus. Beide Befehle starten und entfernen jeweils eine eigene
Umgebung. Der kleine Test richtet die Entwicklungsumgebung in
`ingestion/.venv` ein. Verwende dafür einen frischen Checkout, falls dort
bereits eine Umgebung für ein anderes Betriebssystem liegt.

| Befehl | Erwartetes Ergebnis |
| --- | --- |
| `./dev.sh stack-check-pipeline` | `Pipeline passed` nach Prüfung des Transports, der 10 Wh Hausverbrauch im Mischfall und der Qualitätsfälle. |
| `./dev.sh stack-check-million` | `Million check passed` mit 1.000.000 Änderungen, 200.001 Minuten und 1.200.006 geprüften Ergebniszeilen bei 100 % Abdeckung. |

Der [Millionenlauf](million-measurements.md) prüft seine Ergebnisse selbst.
Der Abschlussbericht nennt Commit, Umgebung und Messdauer. Die Laufzeit
hängt vom Rechner ab. Beide Prüfungen lassen sich mit Strg+C abbrechen.
Bei einem harten Prozessabbruch kann die automatische Bereinigung ausbleiben.
Dann zuerst den protokollierten Projektnamen und die zugehörigen Container
prüfen. Nur das betroffene Projekt mit `./dev.sh stack-down --env-file .env.example --project-name PROJEKTNAME`
stoppen. Dieser manuelle Stopp erhält die Volumes.
