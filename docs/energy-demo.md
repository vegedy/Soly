# Energieflüsse selbst prüfen

Der Haushalt verbraucht in zwei aufeinanderfolgenden Minuten jeweils 10 Wh.
Warum liefert er zuerst 30 Wh ins Netz und bezieht dann 20 Wh?
Mit zwei SQL-Abfragen prüfst du die Energiebilanz und die Datenabdeckung
für drei simulierte Minuten. Du brauchst weder eine PV-Anlage noch einen
lokalen SQL-Client.

**[Quickstart](#quickstart) · [Sollwerte](#sollwerte) · [Pipeline und Lasttest](#pipeline-und-lasttest) · [Manueller Weg](manual-demo.md)**

## Quickstart

Verwende Bash mit Git, Python 3.12 samt `venv` und Docker für Linux amd64
mit Compose ab 2.24. Unter Windows mit Docker in WSL2 die Demo dort starten.
Für die erste Ausführung brauchst du Netzwerkzugriff oder die passenden
Pakete und Images im Cache. Als [Richtwert](local-infrastructure.md#voraussetzungen)
gelten 4 CPU-Kerne, 8 GiB RAM und 20 GiB freier Speicher für Docker.

### Geprüften Stand laden

Die Submodule verwenden SSH. Die temporäre Git-Option im Beispiel lädt sie
über HTTPS und ändert keine globale Einstellung. Die Commit-ID fixiert den
[geprüften Programmstand](demo-validation.md) einschließlich der Service-Versionen.
Lass diese Anleitung im Browser geöffnet, da der Prüfstand vor der
Veröffentlichung des Prüfprotokolls festgehalten wurde.

```bash
git clone https://github.com/vegedy/Soly.git
cd Soly
git switch --detach dfb1203fd3d8f95631f2ca3b9189d78ebff216a3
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

Der Befehl erzeugt acht Startwerte und zehn Änderungen. Er startet Kafka,
Flink und PostgreSQL in einem eigenen Compose-Projekt mit freien lokalen
Ports. Nach dem Replay prüft er die drei Minuten und öffnet `psql` mit der
Auswertungs-ID `soly-demo`. Die Sitzung bleibt für eigene Abfragen offen.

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
  [Checkout über HTTPS](#geprüften-stand-laden) funktioniert ohne SSH-Schlüssel.
- **Docker ist nicht erreichbar.** Prüfe mit `docker info` und
  `docker compose version` in derselben Shell, in der du die Demo startest.
- **HTTP-Fehler bei der lokalen Flink-Abfrage.** Wenn ein Proxy gesetzt ist,
  prüfe, ob `localhost` und `127.0.0.1` in `NO_PROXY` ausgenommen sind.
  Ein erfolgreicher Download allein bestätigt noch keinen lokalen Zugriff.

## Sollwerte

Anlage `demo_001`, 1. Januar 2026. Jede Zeile umfasst eine volle UTC-Minute.
Alle Energiemengen stehen in Wh.

| UTC | Haus | PV | Netzbezug | Einspeisung | Laden | Entladen |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 00:00 | 10 | 0 | 30 | 0 | 20 | 0 |
| 00:01 | 10 | 20 | 0 | 30 | 0 | 20 |
| **00:02** | **10** | **0** | **20** | **0** | **10** | **0** |

Die [Originalausgabe der Minutenabfrage](assets/screenshots/minutes.png)
zeigt die Spaltennamen der Datenbank. `import_wh` und `export_wh` beziehen
sich auf das Netz, `charge_wh` und `discharge_wh` auf die Batterie.

**Die mittlere Minute nachrechnen.** Um 00:01 UTC liefern PV und Batterie
je 20 Wh. Nach Abzug von 30 Wh Einspeisung bleiben 10 Wh für das Haus.

**Die letzte Minute nachrechnen.** Zwischen 00:02 und 00:03 UTC liefert
die PV-Anlage 0 W. Eine Minute entspricht 1/60 Stunde.

- Netzbezug → 1.200 W × 1/60 h = **20 Wh**
- Batterieladung → 600 W × 1/60 h = **10 Wh**
- Hausverbrauch → 20 Wh − 10 Wh = **10 Wh**

PV-Ertrag, Einspeisung und Entladung sind gültige 0 Wh.

**Wenn PV und Netz gleichzeitig liefern.** Im separaten Pipeline-Test
ergeben 900 W PV + 300 W Netzbezug − 600 W Ladung ebenfalls 600 W
Hausleistung. In einer Minute sind das 15 Wh PV, 5 Wh Bezug, 10 Wh Ladung
und 10 Wh Hausverbrauch. Wie viel der 5 Wh Netzbezug in die Batterie floss,
ist ohne weitere Messung oder Zuordnungsregel offen. Die Bilanz erlaubt
hier jeden Anteil zwischen 0 und 5 Wh.

### Vollständigkeit und Datenlücken

[minutes.sql](../sql/minutes.sql) gruppiert innerhalb einer Auswertung
nach Anlage und Minute. `complete_metrics = 6` bedeutet, dass alle sechs
Minutenwerte vorliegen. [coverage.sql](../sql/coverage.sql) zeigt hier 18
Zeilen mit je 60 gültigen Sekunden und leeren Qualitätsgründen.
`valid_s = 60` beschreibt die Gültigkeit der Zustände über die ganze Minute.
Auch ohne neue Meldung [gilt der letzte Zustand weiter](architecture.md#wann-ist-eine-zahl-belastbar).
Ob ein Sensor noch erreichbar ist, zeigt die Abfrage nicht.

<details>
<summary>Alle 18 Zeilen aus der SQL-Sitzung ansehen</summary>

![Für jede der sechs Kennzahlen in allen drei Minuten gilt valid_s = 60. Es fehlt keine Sekunde.](assets/screenshots/coverage.png)

[In Originalgröße öffnen](assets/screenshots/coverage.png) · [Prüfprotokoll](demo-validation.md)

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
