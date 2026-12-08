# Rechenkern für Leistung und Energie

Das Processing-Modul `soly_processing.energy` verarbeitet Messungen nach dem
[Ereignisvertrag v1](data-contract.md). Aufruf und Python-Schnittstelle stehen
in der [Processing-Anleitung des integrierten Commits](https://github.com/vegedy/Soly-Processing/blob/270728eb0ee9ab1a9a703095c25d737bfe725978/README.md#rechenkern-verwenden).
SOLY-24 übernimmt die Flink-Integration mit Watermarks, UTC-Minutenfenstern und
PostgreSQL-Ergebnissen.

## Leistung und Energie

Das installationsspezifische Profil ordnet Entity-IDs den Rollen des
v1-Sensorkatalogs zu. PV und Netz werden von kW in W umgerechnet. Netzbezug und
Batterieladung sind positiv, Netzeinspeisung und Batterieentladung negativ.
Hausleistung ist `PV + grid − battery_net`. Verbindlich für die Bilanz ist der
einmal zugeordnete Batterienettowert. SOC, Shelly und Wallbox sind zusätzliche
Sensorwerte. Eine negative Hausleistung bleibt vorzeichenbehaftet und erhält
die Diagnose `negative_house_power`.

Der Kern hält Leistung stückweise konstant. Eine Änderung gilt ab `ts`, ein
Snapshot ab `valid_from`. Alle Änderungen mit demselben effektiven Zeitpunkt
werden atomar angewendet. Wiederholungen mit identischem Rohstring wirken
einmal. Verschiedene Rohstrings erzeugen einen Konflikt, der bis zur nächsten
eindeutigen Zustandsmeldung für den Sensor gilt. Ticks liefern Zeitfortschritt
für die aufrufende Schicht.

Die Integration läuft über ein halboffenes Intervall `[start, end)`. Der Zustand
vor der Initialisierung fehlt und wird ab dem ersten gültigen Wert integriert.
Eine Gruppe genau bei `end` gehört zum folgenden Intervall. Aufeinanderfolgende
Intervalle können den Zustand an der gemeinsamen Grenze übernehmen. Eine
abschnittsweise konstante Leistung `P` in W trägt für `Δt` in Mikrosekunden
`P × Δt / 3 600 000 000` Wh bei. Die Rechnung verwendet ganzzahlige Zeitdifferenzen
und `Decimal` mit 34 signifikanten Stellen und Rundung zur geraden Nachbarziffer
bei Gleichstand (`ROUND_HALF_EVEN`). Die gerundeten handberechneten Sollfälle
verwenden eine absolute Toleranz von `10⁻¹² Wh`.

Bei 900 W PV, 300 W Netzbezug und 600 W Batterieladung beträgt die Hausleistung
600 W. Eine lückenlos gültige Minute liefert 10 Wh Hausenergie, 15 Wh PV-Energie,
5 Wh Netzbezug und 10 Wh Batterieladung. Netzexport und Batterieentladung sind
in dieser Minute jeweils als gültige 0 Wh ausgewiesen.

## Abdeckung je Energiemenge

Hausenergie setzt gültige Werte für PV, Netz und Batterie voraus. PV-Energie
braucht den PV-Wert, die getrennten Import- und Exportenergien den Netzwert und
die Lade- und Entladeenergien den Batterienettowert. Die Richtungsenergien sind
nichtnegative Beträge. Bei gültigem Netzexport zählt der Netzimport als gültige
Nullleistung. Unbekannte, nicht endliche, außerhalb der v1-Grenzen liegende
oder widersprüchliche Werte erhalten einen Qualitätsgrund.

Die Schnittstelle gibt je Energiemenge die Dauer gültiger, fehlender,
ungültiger und konfliktbehafteter Abschnitte an. Die Teilsumme bezieht sich auf
die gültige Dauer. Vollständige Energie wird ausschließlich bei lückenloser
gültiger Abdeckung ausgegeben. Fehlt zum Beispiel am Anfang die Batterie,
können PV- und Netzenergie vollständig sein, während für die Hausenergie nur
die Energie nach der Initialisierung der Batterie verfügbar ist.

Die fachlichen Solltests laufen im Processing-Service ohne laufende Dienste.
Der [Ende-zu-Ende-Test](transport-job.md#ende-zu-ende-test) prüft weiterhin den
technischen Transport von Messungen und Ticks bis PostgreSQL.
