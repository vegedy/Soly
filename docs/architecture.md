# Wie Soly aus Messwerten eine Energiebilanz berechnet

Ein Stromzähler meldet 1.200 W Netzbezug. Wie viel davon verbraucht der
Haushalt? Die Antwort hängt davon ab, was PV-Anlage und Speicher im selben
Zeitraum tun. Soly führt die drei Leistungswerte in Ereigniszeit zusammen
und liefert sechs Energiemengen je Anlage und UTC-Minute. Eine SQL-Abfrage
zeigt, welche Ergebnisse über die volle Minute belastbar sind.

[Demo starten](energy-demo.md) · [Bilanz nachrechnen](#vom-watt-zur-wattstunde) ·
[Nachweise prüfen](#was-die-tests-belegen) · [Zur README](../README.md)

## Vom Simulator bis zur Datenbank

![Der Simulator erzeugt JSONL auf dem Host. Die Ingestion sendet Ereignisse an Kafka. Der Flink-Energiejob berechnet die Minutenwerte und schreibt sie per JDBC nach PostgreSQL.](assets/diagrams/architecture.svg)

[Diagramm in Originalgröße](assets/diagrams/architecture.svg) ·
[Compose-Konfiguration](../compose.yml) · [Ablauf einzeln ausführen](manual-demo.md)

Die [Demo](../scripts/energy_demo.py) spielt einen begrenzten, synthetischen
Datenstrom mit der Anlagenkennung `demo_001` ab. So lässt sich der Streaming-Job
ohne reale PV-Anlage prüfen. Die Zeitstempel bilden ein Testszenario ab.
Insbesondere ist PV-Ertrag um 00:01 UTC kein beobachteter Wetterverlauf.
Ein Live-Anschluss an Hausgeräte und eine Reporting-Oberfläche gehören nicht
zum gezeigten System.

1. **Messwerte erzeugen.** Der [Simulator](https://github.com/vegedy/Soly-Simulator/tree/bc3e97f461aa82c23deab15ca90b02ae5f373c36/src/soly_simulator)
   liefert mit Seed 42 acht Startwerte und zehn Änderungen. Jede Zeile der
   temporären JSONL-Datei enthält einen Rohzustand als Zeichenkette. Ein
   Startwert gilt ab `valid_from`, eine Änderung ab `ts`.
2. **Ereignisse zuordnen.** Die [Ingestion](https://github.com/vegedy/Soly-Ingestion/blob/e2e913db19f76ec34c929615a064ba8fbaf1e3d8/src/soly_ingestion/replay.py)
   prüft die Struktur und gleicht Sensoren mit dem [Anlagenprofil](../contracts/v1/examples/sensor-profile.json)
   ab. Sie ergänzt die konfigurierte Anlagen-ID, verwendet deren UTF-8-Bytes
   als Kafka-Schlüssel und sendet zusätzlich 23 Zeitmarken (Ticks). Damit
   erreichen 41 Ereignisse den Broker. Ein Tick liefert keine Leistung.
3. **Leser entkoppeln.** Kafka hält Ereignisse in der Reihenfolge ihrer
   Aufnahme je Partition vor. Das erlaubt weiteren Consumer-Gruppen, die
   verfügbaren Ereignisse unabhängig zu lesen. Die Reihenfolge am Broker
   kann von der zeitlichen Reihenfolge der Messungen abweichen.
4. **Minuten berechnen.** Der JobManager koordiniert den Flink-Job.
   Auf dem TaskManager prüft der [Energiejob](https://github.com/vegedy/Soly-Processing/blob/8049afbd16673dfa570f1edf6cafa3622ef84390/src/soly_processing/energy_job.py)
   die Ereignisse, gruppiert nach Anlage und hält Sensorzustände über
   Minutengrenzen hinweg. Flink kann so auch bei unregelmäßigen Änderungen
   die Dauer jedes Zustands berücksichtigen.
5. **Ergebnisse abfragen.** PostgreSQL speichert pro Minute sechs Zeilen
   samt Qualitätsangaben. [minutes.sql](../sql/minutes.sql) stellt die Werte
   nebeneinander. [coverage.sql](../sql/coverage.sql) zeigt, welche Zeit pro
   Kennzahl gültig war. Für diese Abfragen genügt der mitgelieferte Client.

Der [Transportjob](transport-job.md) ist ein zweiter Leser von Kafka. Er
speichert Rohereignisse nach Topic, Partition und Offset. Der Pipeline-Test
und der Millionenlauf nutzen ihn zur Kontrolle. Die kleine Demo startet nur
den Energiejob. Er liest direkt aus Kafka und benötigt keine Rohdatentabelle.

## Vom Watt zur Wattstunde

Der [Rechenkern](energy-core.md) vereinheitlicht die Einheiten in Watt.
Beim Netz bedeutet ein positives Vorzeichen Bezug, bei der Batterie Ladung.
Einspeisung und Entladung haben negative Vorzeichen. Der Ladezustand in
Prozent geht nicht in die Leistungsbilanz ein.

**Hausleistung = PV-Leistung + Netzleistung − Batterieleistung**

| Demo am 1. Januar 2026 | PV | Netz | Batterie | Haus |
| --- | ---: | ---: | ---: | ---: |
| 00:01 UTC | 1.200 W | −1.800 W | −1.200 W | 600 W |
| 00:02 UTC | 0 W | +1.200 W | +600 W | 600 W |

Für eine Minute konstanter Leistung ergeben 600 W × 1/60 h genau **10 Wh**.
Um 00:01 UTC speist das Haus trotz fehlenden Netzbezugs 30 Wh ein. Um
00:02 UTC gehen von den 20 Wh Netzbezug 10 Wh an das Haus und 10 Wh in die
Batterie. Der Speicher wechselt die Richtung, der Hausverbrauch bleibt gleich.

**Was passiert bei Änderungen innerhalb der Minute?** Soly hält jeden Wert
bis zur nächsten Änderung konstant. Bei 600 W für 20 Sekunden und 900 W für
40 Sekunden ergeben sich (600 × 20 + 900 × 40) / 3.600 ≈ 13,33 Wh.
Ein einfaches Mittel der beiden Messwerte ergäbe nur 12,5 Wh. Ein Ereignis
genau um 00:03:00 gehört bereits zur nächsten Minute.

**Woher kommt der Ladestrom?** In der zweiten Beispielminute fehlt jede
andere Quelle. Liefern PV und Netz gleichzeitig, lässt sich die Zuordnung
aus der Bilanz allein nicht ableiten. Im [Mischfall](energy-demo.md#sollwerte)
sind zwischen 0 und 5 Wh Netzstrom für die Ladung möglich.

## Wann ist eine Minute fertig?

Flink ordnet Messungen nach ihrer Ereigniszeit. Gleichzeitig wirksame
Änderungen werden gemeinsam angewendet. Pro aktiver Partition markiert eine
*Watermark*, bis zu welcher Zeit die Verarbeitung fortgeschritten ist.
Standardmäßig liegt sie 30.001 ms hinter der höchsten beobachteten
Ereigniszeit in Millisekunden. Am Fenster gilt das Minimum der aktiven
Partitionen. Nach 60 Sekunden Inaktivität kann eine Partition diesen
Fortschritt freigeben.

Deshalb endet die Demo nicht mit der letzten Messung. Fünf zusätzliche Ticks
reichen bis 00:03:40 UTC. Die Watermark der einzigen Partition erreicht damit
00:03:09,999 UTC und kann die Minute bis 00:03 abschließen. Der Nachlauf
ändert die Auswertungsgrenze nicht. Zu spät eintreffende Messungen erscheinen
im Log als `SOLY_ENERGY_LATE`. Die [Fensterregeln](energy-windows.md#fortschritt-und-begrenzter-nachlauf)
beschreiben Zähler, Grenzfälle und Konfiguration.

## Wann ist eine Zahl belastbar?

**Gültigkeit und Aktualität sind zwei verschiedene Fragen.** `valid_s` zählt
die Sekunden, für die alle benötigten Sensorzustände gültig sind. Nach dem
[Ereignisvertrag v1](data-contract.md) verfallen Werte ohne neue Meldung
nicht. Bleibt die letzte Hausleistung von 600 W eine weitere Minute bestehen
und schreitet die Ereigniszeit durch Ticks fort, ergeben sich wieder 10 Wh
und `valid_s = 60`. Daraus lässt sich weder der Zeitpunkt der letzten Messung
noch die Erreichbarkeit der Sensoren ablesen.

Für die Hausbilanz müssen PV-, Netz- und Batteriewerte gleichzeitig gültig
sein. Liegt der erste Batteriewert erst ab Sekunde 30 vor, fehlen dem Haus
die ersten 30 Sekunden. Bei anschließend 600 W sind nur 5 Wh abgedeckt.
Der Netzbezug kann trotzdem für die ganze Minute vorliegen.

| Beobachtung | Interpretation |
| --- | --- |
| `energy_wh = 0` | Die ganze Minute ist gültig. In dieser Richtung floss keine Energie. |
| `energy_wh IS NULL` | Weniger als 60 Sekunden sind gültig. Mögliche Gründe sind fehlende, ungültige oder widersprüchliche Zustände und angeschnittene Fenster. |
| `valid_s = 30`, `covered_wh = 5` | Die 5 Wh gelten nur für die 30 gültigen Sekunden. Ohne gültige Dauer ist auch `covered_wh` gleich `NULL`. |
| `conflict_s > 0` | Unterschiedliche Rohzustände für denselben Sensor zum selben Zeitpunkt widersprechen sich. |
| Eine erwartete Zeile fehlt | Die Abfrage kann dafür keinen Qualitätsgrund liefern. Anzahl und Zeitgrenzen separat prüfen. |

Der [Ergebnisvertrag](energy-windows.md#ergebnisvertrag-v1) unterscheidet
gültige, fehlende, ungültige und widersprüchliche Dauer. Die [Tabellendefinition](../docker/energy-windows-v1.sql)
identifiziert ein Ergebnis über Auswertung, Anlage, Minutenbeginn und Kennzahl.
Ein JDBC-UPSERT aktualisiert eine vorhandene Zeile mit demselben Schlüssel.
Für einen anderen Versuch eine neue Auswertungs-ID wählen.

## Warum diese Architektur?

Für die drei Demominuten würde ein Python-Skript genügen, das die Datei
sortiert, die Leistungen integriert und eine CSV-Datei schreibt. Soly soll
auch dann Minuten abschließen können, wenn der Datenstrom weiterläuft.
Beim [Millionenlauf](../scripts/check_million.py) lesen außerdem zwei Jobs
dieselben Ereignisse unabhängig voneinander.

| Entscheidung | Nutzen für Soly | Aufwand gegenüber der einfacheren Lösung |
| --- | --- | --- |
| Kafka statt direkter Übergabe an den Energiejob | Der Transportjob kann die Rohereignisse zur Kontrolle lesen, während der Energiejob die Bilanz berechnet. Beide Leser haben eigene Lesepositionen. | Der Broker braucht Speicher. Für jedes Topic sind Partitionierung und Aufbewahrung zu planen. |
| Flink statt eines Python-Skripts über die gesamte Datei | Flink hält den Zustand je Anlage und schließt Minuten anhand der Watermark ab. So kann Soly verspätete Meldungen bis zum Fensterschluss einordnen. | JobManager und TaskManager brauchen zusätzliche Ressourcen. Eine höhere Toleranz für verspätete Meldungen verzögert den Abschluss. |
| PostgreSQL statt CSV-Dateien | Die [SQL-Abfrage](../sql/coverage.sql) zeigt Energie und Datenqualität je Kennzahl. Bei einer Wiederholung aktualisiert der Job vorhandene Zeilen per UPSERT. | Der Datenbankdienst braucht ein Schema, persistenten Speicher und einen passenden JDBC-Treiber. |
| Docker Compose statt einzelner lokaler Installationen | Dieselbe Konfiguration startet die Dienste für den lokalen Versuch und die CI. Eigene Projekte trennen die Daten der Testläufe. | Der erste Build lädt große Images. Der lokale Aufbau bleibt an einen Docker-Host gebunden. |

Die [Technologieentscheidungen](../Soly-Technologieentscheidungen.md) erklären
die Auswahl der Versionen, Image-Digests und Connectoren. In der Demo laufen
Simulator und Ingestion als Python-Prozesse auf dem Host. Beide Flink-Rollen
verwenden dasselbe Processing-Image, damit Python, Java und Connectoren
zusammenpassen. Für die Wiederholung sind auch die
[fixierten Service-Commits](energy-demo.md#geprüften-stand-laden) wichtig.

## Betrieb und Grenzen

| Eigenschaft | Umsetzung und Grenze |
| --- | --- |
| Zuverlässigkeit | Flink sichert den Zustand alle zehn Sekunden mit At-Least-Once-Checkpoints. Der [Wiederholungstest](energy-windows.md#wiederholung-und-prüfung) belegt den UPSERT. Die Wiederherstellung aus einem Checkpoint und durchgängiges Exactly-Once sind offen. |
| Skalierung | Die Partitionszahl beim Jobstart bestimmt die Parallelität. Dafür braucht der TaskManager genügend Slots. Mehr Partitionen können mehrere Anlagen verteilen. Der Zustand einer einzelnen Anlage bleibt an einen Schlüssel gebunden. Der lokale Broker hat keine Replikation auf einen zweiten Rechner. |
| Wartbarkeit | Drei getrennte Repositories erlauben unabhängige Änderungen. Die [Integrationsprüfung](../CONTRIBUTING.md#einrichtung-und-prüfungen) vergleicht die Vertragskopien und ihre Herkunft. Änderungen an Schnittstellen müssen über die Repositories hinweg koordiniert werden. |
| Governance | [Vertrag v1](data-contract.md), Sensorprofil und Auswertungs-ID machen die Bedeutung der Werte nachvollziehbar. Für Wiederholungen auch Eingaben, Parameter und Commit festhalten. Die ID allein beschreibt die Eingaben nicht. |
| Datenschutz | Die Beispiele enthalten synthetische Zustände. Reale Verbrauchsverläufe könnten Anwesenheit erkennen lassen. Vor einem Einsatz mit Haushaltsdaten wären Zugriff, Aufbewahrung und Löschung zu regeln. |
| Datensicherheit | Der [lokale Stack](local-infrastructure.md) bindet Host-Ports an 127.0.0.1. Kafka nutzt PLAINTEXT, die Beispielzugänge sind öffentlich. Für einen netzübergreifenden Betrieb fehlen unter anderem Transportverschlüsselung, Zugriffskontrollen und eine sichere Verwaltung der Zugangsdaten. |

## Was die Tests belegen

| Einstieg | Prüffrage | Nachweis |
| --- | --- | --- |
| [Demo](energy-demo.md) | Stimmt die Energiebilanz? | Drei Minuten, 18 vollständige Werte und ein [separater SQL-Lückentest](demo-validation.md#kleine-auswertung). |
| [Pipeline-Test](transport-job.md#ende-zu-ende-test) | Was passiert bei mehreren Partitionen und Störungen? | Rohereignisse, Mischfall, Teilfenster, verspätete Daten und wiederholtes Schreiben. |
| [Millionenlauf](million-measurements.md) | Bleiben die Ergebnisse über einen langen simulierten Zeitraum korrekt? | 1.000.000 Änderungen mit Zeitstempel, 8 Startwerte und 1.200.011 Ticks ergeben 2.200.019 Rohereignisse. 200.001 Minuten × 6 Kennzahlen ergeben 1.200.006 geprüfte Ergebniszeilen. |

Beim [Lauf vom 19. Dezember 2026](demo-validation.md#eine-million-messwertänderungen)
vergingen vom Replay-Start bis zum Ende der Datenbankprüfungen 731,230 s.
Das entspricht 1.367,56 Änderungen pro Sekunde auf diesem Rechner. Die Daten
liefen beschleunigt ein. Für eine Aussage zur Latenz müsste man zusätzlich
messen, wie viel reale Zeit zwischen der Aufnahme eines Ereignisses und der
Sichtbarkeit des betreffenden Ergebnisses verstreicht.

**Ausblick.** Heute integriert Soly direkt in UTC-Minuten. Die geplanten
[Zehnsekundenfenster und lokalen Kalendertage](energy-windows.md#einordnung-in-die-geplante-fensterhierarchie)
würden weitere Zeitauflösungen ermöglichen. Für einen künftigen Batch-Abgleich
könnte ein separater Job dieselben archivierten Rohereignisse nach dem
v1-Vertrag auswerten. Eine eigene Auswertungs-ID würde den Vergleich mit den
Streamingergebnissen erlauben, ohne sie zu überschreiben.
