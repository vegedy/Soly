# Zu Soly beitragen

## Orientierung

Alle Aufgaben werden als Issues in [vegedy/Soly](https://github.com/vegedy/Soly/issues)
geführt, auch bei Änderungen an einzelnen Services. Das Hauptrepo enthält den
versionierten [Ereignisvertrag](docs/data-contract.md), Vertragsprüfungen und die
konkreten Service-Commit-Verweise. Die Services sind eigenständige Repositories:

| Pfad | Repository | Verantwortung |
|---|---|---|
| `simulator/` | [Soly-Simulator](https://github.com/vegedy/Soly-Simulator) | synthetische Rohmessungen und Replay-Datensätze |
| `ingestion/` | [Soly-Ingestion](https://github.com/vegedy/Soly-Ingestion) | JSONL-Replay, Validierung, Anlagenzuordnung und Kafka-Publishing einschließlich Ticks |
| `processing/` | [Soly-Processing](https://github.com/vegedy/Soly-Processing) | Kafka-Verarbeitung, fachliche Normalisierung, Event-Time-Energieintegration und PostgreSQL-Ergebnisse |

Mit [stack-demo](docs/energy-demo.md) kannst du die Energiebilanz prüfen.
Für eigene Jobs verwende die [Stack-Anleitung](docs/local-infrastructure.md).
Die [Technologieentscheidungen](Soly-Technologieentscheidungen.md) trennen ausgewählte
Versionen, implementierten Stand und ausstehende Nachweise. Der
[Git-Workflow](Soly-Issue-und-Git-Workflow.md) beschreibt die Namens- und
Integrationsregeln ausführlich. Die jeweilige AGENTS.md fasst Arbeitsregeln zusammen.

## Vom Issue zum integrierten Stand

1. Das zentrale Issue lesen: Umfang, Voraussetzungen und Akzeptanzkriterien
   prüfen. Änderungen auf tatsächlich betroffene Repositories begrenzen.
2. Den gespeicherten Gesamtstand mit vollständiger Historie klonen:

   ```bash
   git clone --recurse-submodules git@github.com:vegedy/Soly.git
   cd Soly
   ```

   Bei vorhandenem Checkout zuerst eigene Änderungen sichern und den Hauptrepo-
   `main` aktualisieren (`git switch main`, `git pull --ff-only`). Dann
   `git submodule update --init --recursive` ausführen. Das setzt Submodule auf
   die gespeicherten Commits und kann sie in einen **detached HEAD** versetzen.
   `git submodule update --remote` ist dagegen eine bewusste Versionsaktualisierung.
3. Im Hauptrepo und jedem zu ändernden Service vom aktuellen `origin/main`
   einen Arbeitsbranch anlegen. Beispiel für Issue #17 (im jeweiligen Repository):

   ```bash
   git fetch origin
   git switch -c SOLY-17_repository_guidance origin/main
   git status --short --branch
   ```

   Vor Service-Änderungen immer den aktiven Branch prüfen; jeder Service besitzt
   eigene Git-Historie und Remotes. Bei einem eigenständigen Service-Checkout
   gelten dieselben Schritte; ein Hauptrepo ist für Service-Prüfungen unnötig.
4. Implementieren und passend prüfen. Commits und PR-Titel auf Englisch, z. B.
   `SOLY-17 Document repository guidance`. Nur geprüfte, vorgesehene Dateien
   committen und den Branch mit `git push -u origin SOLY-17_repository_guidance`
   veröffentlichen. Diff prüfen und tatsächliche Testergebnisse dokumentieren.
5. Pro betroffenem Service einen PR nach `main` öffnen. In dessen Beschreibung
   `Refs vegedy/Soly#17` verwenden, ohne Abschluss-Schlüsselwort. Review und Merge
   führt der Nutzer durch; Coding-Agenten geben PRs nicht selbst frei und mergen
   sie nicht. Es entsteht dadurch keine zusätzliche Branch-Protection-Regel.
6. Nach dem Service-Merge im Hauptrepo-Arbeitsbranch die tatsächlich gemergten
   Service-Commits übernehmen. Beispiel für einen geänderten Simulator:

   ```bash
   git -C simulator fetch origin
   git -C simulator switch --detach <gemergter-service-commit>
   git diff --submodule=log
   git add simulator
   git commit -m "SOLY-17 Integrate repository guidance"
   ```

   Nur saubere Service-Arbeitskopien umschalten; übrige geänderte Services ebenso
   integrieren. Ein detached HEAD ist für das Fixieren eines fertigen Commits in
   Ordnung, für neue Entwicklung zuerst wieder einen Arbeitsbranch anlegen.
   Alle referenzierten Commits müssen gepusht und erreichbar sein.
7. Den integrierten Stand einschließlich `service_copies` prüfen und den Hauptrepo-
   Branch pushen. Der abschließende Hauptrepo-PR nach `main` nennt Service-PRs,
   Tests und Einschränkungen und verwendet `Closes #17`, sobald er die Aufgabe
   vollständig abschließt. Erst sein Merge durch den Nutzer schließt das Issue
   automatisch (bei entsprechender GitHub-Einstellung).

Wird der Hauptrepo-PR schon vor den Service-Merges vorbereitet, bleibt er ein
**Entwurf** mit `Refs vegedy/Soly#17`. Vorläufige Verweise auf gepushte Service-
Branch-Commits ausdrücklich kennzeichnen. Nach den Service-Merges müssen die
resultierenden Commits übernommen und die Integration erneut geprüft werden;
bei Squash/Rebase unterscheiden sie sich von den vorläufigen Commits. Erst dann
zum abschließenden PR mit `Closes #17` machen. Das Issue bis dahin offen lassen.
Bei reinen Hauptrepo-Aufgaben entfallen Service-PRs und Submodule-Aktualisierungen.

## Einrichtung und Prüfungen

Alle Python-Projekte verwenden lokal Python **3.12.x** und eine eigene `.venv`.
CI und Docker sind auf **3.12.15** festgelegt. Die Entwicklungsbefehle werden
unter Linux und Windows getestet; konkrete Umgebungen und Ergebnisse stehen im
[Prüfprotokoll](docs/development-validation.md).
Keine globale Paketinstallation. Befehle stets im jeweiligen Repository ausführen.

Die gemeinsamen Einstiege laufen ohne Shell-Aktivierung und unabhängig vom
Aufrufverzeichnis. Unter Unix im Hauptrepo:

```bash
./dev.sh setup
./dev.sh check
./dev.sh check-integration
```

Unter Windows PowerShell 5.1 oder 7:

```powershell
.\dev.ps1 setup
.\dev.ps1 check
.\dev.ps1 check-integration
```

`setup` erstellt oder verwendet die lokale `.venv` und installiert die
Hash-Locks. `check` prüft ohne Änderungen an den Quellen. Nur `format`
schreibt Formatänderungen. Die gesonderten Stack-Befehle stehen in der
[Infrastrukturanleitung](docs/local-infrastructure.md), der
[Demo](docs/energy-demo.md) und beim [Millionenlauf](docs/million-measurements.md).

Das Hauptrepo installiert kein eigenes Paket. `check-integration` benötigt alle
drei initialisierten Submodule und die vollständige Hauptrepo-Historie;
kein Entwicklungsbefehl aktualisiert Submodule automatisch.

Jeder Service besitzt dieselben eigenständig nutzbaren Einstiege mit
`setup`, `check`, `format` und zusätzlich `docker-smoke`. Details:
[Simulator](https://github.com/vegedy/Soly-Simulator/blob/bc3e97f461aa82c23deab15ca90b02ae5f373c36/README.md), [Ingestion](https://github.com/vegedy/Soly-Ingestion/blob/e2e913db19f76ec34c929615a064ba8fbaf1e3d8/README.md),
[Processing](https://github.com/vegedy/Soly-Processing/blob/8049afbd16673dfa570f1edf6cafa3622ef84390/README.md). Processing benötigt Linux x86_64 mit Java 17
und `JAVA_HOME`; unter Windows WSL2 oder Linux-Container verwenden. Native
Windows-/macOS-Unterstützung für Processing wird nicht angeboten. Sein `setup`
installiert den Build-Lock zuerst als Wheels, dann den Dev-Lock mit
`--no-build-isolation`; Simulator/Ingestion installieren den Dev-Lock als Wheels
und anschließend ihr Paket ohne zusätzliche Abhängigkeitsauflösung/Build-Isolation.

`check` führt `pip check`, pytest, Ruff-Linting, Formatprüfung und mypy aus
(Hauptrepo: `tests scripts`; Services: `src tests scripts`). Tool-Caches bleiben
außerhalb des Checkouts. CI nutzt dieselben Befehle mit `--use-current-python`
und dem bereits eingerichteten Interpreter. Lokal erzeugt/verwendet `setup`
standardmäßig eine eigene `.venv` und verändert keine globalen Python-Pakete.

Die Hauptrepo-CI führt Vertrags-, Lint-/Typ- und Herkunftsprüfungen bei Pushes und
PRs nach `main` aus. Service-CI führt Python-Prüfungen bei jedem Push und PR nach
`main` aus; Docker-Build und Smoke-Test laufen dort nur bei Push auf `main` nach
erfolgreichen Python-Prüfungen. Für den integrierten Stand baut der separate
[Pipeline-Job](docs/transport-job.md#ende-zu-ende-test) das Processing-Image
und prüft den vollständigen Transportweg. Bei Laufzeit-/Lock-/Connectoränderungen zusätzlich
betroffene Images und Smoke-Tests gemäß Service-README prüfen. Für reine
Dokumentationsänderungen sind keine erneuten Image-Builds erforderlich.

### README-Grafiken aktualisieren

Unter [docs/assets/diagrams](docs/assets/diagrams) gibt es für `midday`,
`evening` und `pipeline` jeweils eine animierte SVG-Datei und ein Standbild
für reduzierte Bewegung. Übernimm Änderungen an Text, Farben und Geometrie
in beide Dateien. Im Standbild (`-still.svg`) entfallen nur der Stilblock
`<style id="motion">` und die Pfade mit `class="pulse"`.
[Der Vergleichstest](tests/test_readme_diagrams.py) läuft bei jedem `check`.

### Interpreter und Aufrufpfade

Auch andere Arbeitsverzeichnisse und Pfade mit Leerzeichen sind möglich:

```bash
"/pfad mit Leerzeichen/Soly/dev.sh" check
```

```powershell
& 'C:\Projekte mit Leerzeichen\Soly\dev.ps1' check
```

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

## Verträge und bewusste Aktualisierungen

[docs/data-contract.md](docs/data-contract.md) ist die maßgebliche Spezifikation.
Veröffentlichte `contracts/v1/`-Artefakte sind unveränderlich. Jeder Service enthält
identische lokale Kopien und ein `contracts/provenance.json` mit veröffentlichtem
Hauptrepo-Commit und SHA-256-Hashes; die Service-README verlinkt die Spezifikation
auf genau diesem Commit. Keine Runtime-Downloads oder Imports aus Nachbarrepos.
Neue Semantik braucht eine neue Vertragsversion. Bei einer Vertragsaktualisierung
alle Artefakte, Herkunftsmanifest und unveränderlichen Spezifikationslink gemeinsam
übernehmen und die zentralen Vertrags-/Herkunftsprüfungen ausführen.

Direkte Abhängigkeiten, transitive Hash-Locks, Basis-Digests und Connector-Locks
nicht beiläufig erneuern. Grund, geänderte Eingaben und Validierung im PR nennen;
die Verfahren stehen in den Service-READMEs und im
[Technologiedokument](Soly-Technologieentscheidungen.md). Flink und PyFlink gemeinsam
bewerten, kompatible Connectoren beibehalten. Secrets, private Rohdaten, `.venv`,
Caches und generierte Artefakte gehören nicht in Commits. Fehlende oder gescheiterte
Prüfungen ausdrücklich nennen; historische Nachweise nicht als neue Tests ausgeben.

`check-integration` vergleicht auch die gemeinsamen Entwicklungsdateien der drei
Services mit dem Hauptrepo. Nur die explizite `PROJECT`-Kennung in `scripts/dev.py`
darf abweichen. Änderungen an gemeinsamen Wrappern, Ablaufsteuerung und Tests
immer in allen Repositories übernehmen; die Services bleiben eigenständig nutzbar.
