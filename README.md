# Soly

Soly analysiert die Energieflüsse in einem Haushalt mit Photovoltaikanlage
und Batteriespeicher. Die Echtzeit-Datenpipeline berechnet für jede Minute den
Hausverbrauch, den PV-Ertrag, den Netzbezug, die Einspeisung sowie die
Lade- und Entladeenergie der Batterie.

## Eine Energiebilanz ausprobieren

In einer simulierten Minute liefert die PV-Anlage 20 Wh und die Batterie
weitere 20 Wh. Der Haushalt verbraucht 10 Wh, 30 Wh fließen ins Netz.
In der darauffolgenden Minute ohne PV-Ertrag teilt sich der Netzbezug von
20 Wh auf den Haushalt und die Batterieladung auf, jeweils 10 Wh.
Soly berechnet beide Bilanzen und zeigt, ob die Messwerte die gesamte
jeweilige Minute abdecken.

Starte die Demo im [rekursiven Checkout](docs/energy-demo.md#geprüften-stand-laden).
Du brauchst Git, Python 3.12 mit `venv`, Docker für Linux amd64 und Compose ab 2.24.

```bash
./dev.sh stack-demo
```

In der SQL-Sitzung zeigt `\i /tmp/minutes.sql` die drei Minuten und
`\i /tmp/coverage.sql` die Datenabdeckung. Mit `\q` beendest du die Sitzung
und entfernst die temporäre Demo samt Daten.

[Sollwerte und Prüfablauf](docs/energy-demo.md) ·
[Schritt für Schritt](docs/manual-demo.md) ·
[Eine Million Messungen](docs/million-measurements.md)

## Ereignisvertrag v1

Die verbindliche Schnittstelle für Simulator/Replay → Ingestion → Kafka →
Processing steht in [docs/data-contract.md](docs/data-contract.md).
[contracts/v1/](contracts/v1/) enthält die versionierten JSON-Schemata, den
Sensorkatalog und ausschließlich synthetische Positiv-/Negativbeispiele.
Der synthetische JSONL-Replay ist mit der lokalen Kafka-Konfiguration
reproduzierbar. [Beispiel und Broker-Prüfung](docs/jsonl-replay.md)
Der [Simulator](simulator/README.md#reproduzierbare-messdaten) erzeugt dafür
reproduzierbare PV- und Batteriemessungen. Mit `--seed 42 --count 5` entstehen
acht Snapshots und fünf Änderungen für zwei nachrechenbare Minuten.
Der [Flink-Transportjob](docs/transport-job.md) prüft den Kafka-Vertrag
zur Laufzeit und speichert Messungen und Ticks in PostgreSQL.
Der [Rechenkern](docs/energy-core.md) berechnet Hausleistung und Energie aus
v1-Messungen und weist die Abdeckung je Energiemenge aus.
Der [Energiejob](docs/energy-windows.md) speichert die Ergebnisse für UTC-Minuten in PostgreSQL.

## Entwicklungsbefehle

Voraussetzung für lokale Entwicklung: **Python 3.12.x**. `dev.sh`
(POSIX-Shell unter Linux) und `dev.ps1`
(Windows PowerShell 5.1 oder PowerShell 7) delegieren an `scripts/dev.py` mit
Python-Standardbibliothek. Lokal sind alle 3.12-Patchversionen zugelassen.
**CI und Docker bleiben auf Python 3.12.15 festgelegt**; Locks und Image-Pins
werden nicht verändert. Jeder Checkout besitzt eine eigene `.venv`; Aktivierung
ist unnötig. Die Befehle bestimmen den Repository-Pfad selbst. Auch ein Aufruf aus
einem anderen Verzeichnis oder ein Checkout-Pfad mit Leerzeichen funktioniert:

```bash
"/pfad mit Leerzeichen/Soly/dev.sh" setup
"/pfad mit Leerzeichen/Soly/dev.sh" check
```

Im Repository unter Unix:

```bash
./dev.sh setup
./dev.sh check
./dev.sh format
```

Unter Windows PowerShell (mit Python 3.12.x):

```powershell
.\dev.ps1 setup
.\dev.ps1 check
.\dev.ps1 format
# Aus einem anderen Verzeichnis:
& 'C:\Projekte mit Leerzeichen\Soly\dev.ps1' check
```

| Befehl | Wirkung |
|---|---|
| `setup` | Erstellt oder verwendet `.venv`, installiert vorhandene Hash-Locks und prüft Abhängigkeiten. Erneut ausführbar; keine Lock-Neuauflösung. |
| `check` | `pip check`, pytest, Ruff-Linting, Ruff-Formatprüfung und mypy einschließlich `scripts/`; stoppt beim ersten Fehler. |
| `format` | Schreibt ausdrücklich Ruff-Formatänderungen in Projektdateien. |
| `check-integration` | Prüft Service-Vertragskopien, Herkunft und gemeinsame Entwicklungsskripte; benötigt initialisierte Submodule und vollständige Hauptrepo-Historie. |
| `stack-demo` | Prüft drei Minuten und öffnet eine [interaktive SQL-Sitzung](docs/energy-demo.md) in einem temporären Compose-Projekt. |
| `stack-check-pipeline` | Prüft den Datenweg JSONL → Ingestion → Kafka → Flink → PostgreSQL in einem eigenen Docker-Compose-Projekt. [Ablauf und Fehlerprobe](docs/transport-job.md#ende-zu-ende-test) |
| `stack-check-million` | Startet den [manuellen Lastlauf mit einer Million Messungen](docs/million-measurements.md) und prüft Rohdaten, Watermark und alle sechs Energiekennzahlen je Minute. |

`check` formatiert keine Dateien und legt Tool-Caches/Bytecode nicht im Checkout
an. Externe Fehlercodes werden weitergegeben. Diese Python-Prüfbefehle
aktualisieren keine Submodule, löschen keine lokalen Daten und verändern keine
globalen Systemeinstellungen. Der separate `stack-reset --yes` löscht ausdrücklich
die Datenvolumes des ausgewählten lokalen Infrastrukturprojekts.

Interpreterwahl: `SOLY_PYTHON` (ein vollständiger Dateipfad, keine zusätzlichen
Argumente), vorhandene `.venv`, dann `python3.12`/`python3`/`python` unter Unix;
PowerShell versucht vor den Python-Befehlen zusätzlich `py -3.12`. Eine ungeeignete
Python-Version oder unvollständige `.venv` führt zu einem Hinweis, nicht zum
Löschen/Ersetzen. Bei Bedarf die vorhandene Umgebung zuerst selbst prüfen und
beiseitelegen. Einen bestimmten Interpreter auswählen:

```bash
SOLY_PYTHON='/pfad zu Python/bin/python3.12' ./dev.sh setup
```

```powershell
$env:SOLY_PYTHON = 'C:\Pfad zu Python\python.exe'
.\dev.ps1 setup
```


**Unter Linux und Windows getestet:** Hauptrepo, Simulator und Ingestion nutzen
lokal Python 3.12.x und dieselben Hash-Locks. Unter Linux dient `dev.sh` als
Einstieg, unter Windows `dev.ps1` mit Windows PowerShell 5.1 oder PowerShell 7.
`dev.ps1` findet Python über `py -3.12`, sofern weder `SOLY_PYTHON` noch eine
vorhandene `.venv` Vorrang haben. Processing verwendet Linux x86_64 mit Java 17;
unter Windows läuft dieser Entwicklungsweg in WSL2 oder Linux-Containern.
Umgebungen, Ergebnisse und Grenzen stehen im [Prüfprotokoll](docs/development-validation.md).

Falls die lokale PowerShell-Richtlinie Skripte sperrt, die geltende Richtlinie
prüfen oder den Python-Einstieg direkt aufrufen; die Skripte ändern keine
Sicherheitseinstellungen und verwenden keinen Execution-Policy-Bypass:

```powershell
py -3.12 scripts/dev.py setup
& .\.venv\Scripts\python.exe scripts/dev.py check
```

Die CI nutzt `setup --use-current-python` und `check --use-current-python` mit dem
bereits durch Actions eingerichteten Python. Lokal erlaubt `setup` diese Option
nur in einer virtuellen Umgebung; außerhalb davon ist sie ausschließlich mit
`CI=true` vorgesehen. Normalerweise ohne diese Option arbeiten. Die Skripte und
Textdateien verwenden festgelegte Zeilenenden; Vertragsartefakte behalten über
`.gitattributes` ihre exakten Bytes.

Das Hauptrepo installiert ausschließlich `requirements/dev.txt` als gehashte
Wheels und kein eigenes Paket. Die Standardprüfungen benötigen weder Submodule
noch laufende Dienste. Der separate Abgleich benötigt den gespeicherten
Gesamtstand und die vollständige Hauptrepo-Historie:

```bash
./dev.sh check-integration
# PowerShell: .\dev.ps1 check-integration
```

Ruff im Hauptrepo schließt die eigenständigen Service-Verzeichnisse aus;
Service-Prüfungen werden im jeweiligen Service separat ausgeführt.
Die CI prüft das Hauptrepo unter Ubuntu 24.04 über Unix und PowerShell 7,
jeweils in einem Checkout-Pfad mit Leerzeichen. Der separate
Integrationsjob läuft unter Ubuntu mit vollständiger Historie und Submodulen.
Tatsächlich ausgeführte lokale Tests und Plattformgrenzen: [Validierung](docs/development-validation.md).

## Lokaler Infrastruktur-Stack

Kafka, PostgreSQL sowie Flink JobManager und TaskManager starten über dieselben
Entwicklungseinstiege. Voraussetzung sind Docker mit Linux-amd64-Containern und
das Compose-Plugin; Java, PyFlink und eine lokale `.venv` werden hierfür nicht benötigt.

```bash
cp .env.example .env
./dev.sh stack-up
./dev.sh stack-status
./dev.sh stack-smoke
./dev.sh stack-down
```

Unter Windows PowerShell `Copy-Item .env.example .env` und `dev.ps1` verwenden;
bei Docker ausschließlich in WSL2 die Unix-Befehle dort ausführen.
`stack-up` baut das vorhandene Processing-Image mit Cache und verwendet dieselbe
Image-ID für beide Flink-Rollen. `stack-down` erhält die Datenvolumes.
Nur `stack-reset --yes` löscht diese ausdrücklich.

[Anleitung und Konfiguration](docs/local-infrastructure.md) beschreiben frischen
Checkout, localhost-Adressen, Ports, Bereitschaftsprüfungen, Datenerhalt, Reset
und Ressourcenbedarf. [Prüfnachweise](docs/infrastructure-validation.md) halten
die tatsächlich getesteten Umgebungen fest. `stack-up` startet die Infrastruktur.
Die [manuelle Anleitung](docs/manual-demo.md) ergänzt Tabelle, Energiejob und Replay.

## Submodules

Die Komponenten `simulator`, `ingestion` und `processing` sind eigenständige
Git-Repositories. Den gespeicherten Gesamtstand klonen:

```bash
git clone --recurse-submodules git@github.com:vegedy/Soly.git
```

Vorhandene Submodule auf die im Hauptrepository gespeicherten Commits bringen:

```bash
git submodule update --init --recursive
```

Ein bewusstes Aktualisieren auf die jeweiligen neuesten `main`-Stände verändert
dagegen den gespeicherten Gesamtstand und muss anschließend geprüft werden:

```bash
git submodule update --remote --recursive
```

## Mitarbeit und Projektentscheidungen

- [CONTRIBUTING.md](CONTRIBUTING.md): Repository-Aufbau, Einrichtung, Prüfungen und
  vollständiger Weg vom zentralen Issue bis zum integrierten Service-Stand.
- [AGENTS.md](AGENTS.md): kurze Arbeitsregeln für Coding-Agenten.
- [Soly-Issue-und-Git-Workflow.md](Soly-Issue-und-Git-Workflow.md): SOLY-Namenskonventionen,
  Service-PRs und Submodule-Integration; Review und Merge übernimmt der Nutzer.
- [Soly-Technologieentscheidungen.md](Soly-Technologieentscheidungen.md): ursprüngliche
  Versionswahl, inzwischen implementierte Locks/Container/CI und ausstehende Nachweise.

Service-spezifische Einrichtung und Prüfungen stehen in den READMEs unter
[simulator/](simulator/README.md), [ingestion/](ingestion/README.md) und
[processing/](processing/README.md). Insbesondere Processing benötigt einen eigenen
Installationsweg für PyFlink-Quellabhängigkeiten und Java 17.

Die CI prüft zusätzlich den lokalen Setup-Weg in einem frischen Checkout mit
Leerzeichen: Unix-Setup, erneutes PowerShell-Setup mit Erhalt der bestehenden
`.venv`, danach `check` über beide Einstiege ohne `--use-current-python`.
Alle Aufrufe dieses Jobs erfolgen außerhalb des Checkout-Verzeichnisses.
