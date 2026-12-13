# Die Factory schrittweise öffnen

Arbeitsplan zu [ADR 0004](adr/0004-factory-engine.md). Die folgenden
Aufträge dokumentieren den ursprünglichen Zuschnitt der parallelen Arbeiten.
Die ausführbaren Beispiele stehen im [Suchrundgang](../demos/engine-search/README.md),
im [Stationsvertrag](station-contracts.md) und im
[Vergleich der Review-Varianten](review-comparison.md).

## Woran erkennen wir eine bessere Linie?

Angenommen, eine Suche soll passende Einträge zeigen und bei null Treffern
einen verständlichen Hinweis liefern. Die vorhandenen Tests prüfen nur den
Trefferfall. Alle laufen grün. Das Review übersieht die zweite Anforderung.

1. **Feststellen.** Der Worker meldet die tatsächlich ausgeführten Checks.
   Ein fehlender Pflichtbericht blockiert sofort. Sind die Checks grün,
   kann trotzdem ein fachlicher Nachweis fehlen.
2. **Bewerten.** Ein separater Scorer liest nach Abschluss den freigegebenen
   Plan, den Diff und die verfügbaren Testbelege. Für jedes Szenario nennt
   er die Fundstelle und begründet sein Urteil. Im Beispiel ist der Trefferfall
   belegt, der leere Zustand offen. Fehlende Evidenz beweist keinen Produktfehler.
3. **Prüfen.** Ein Mensch kontrolliert die Fundstellen und vergleicht die
   Urteile zunächst mit einigen selbst bewerteten Fällen. Ein falscher
   Alarm spricht für eine bessere Bewertungsregel. Ein wiederholt übersehener
   Randfall liefert eine Hypothese zur Produktionslinie.
4. **Eine Änderung erproben.** Variante B verlangt im Review zu jeder
   Szenario-ID einen Testbeleg oder einen konkreten Befund. Variante A
   bleibt unverändert. Wir spielen dieselben Aufgaben mit derselben Basis,
   denselben Modellversionen, Limits und derselben Bewertungsregel in
   getrennten Arbeitsverzeichnissen durch. Kein Push, PR oder Deployment.
5. **Entscheiden.** Ein vorab zurückgehaltener Verhaltenstest prüft den
   leeren Zustand unabhängig vom Urteil des Scorers. Wir vergleichen je
   Aufgabe über mehrere Wiederholungen die bestätigten Lücken, Fehlalarme,
   Abbrüche, Nacharbeiten, Laufzeit und Kosten einschließlich Bewertung.
   Steigt nur der Score, behalten wir A. Erst bei verlässlichem Nutzen
   innerhalb der vorher vereinbarten Kosten entscheidet der Owner über B.

### Erster Scorer für Anforderungsnachweise

| Urteil je freigegebenem Szenario | Bedeutung |
| --- | --- |
| Belegt | Ein ausgeführter Test prüft das erwartete Verhalten am betreffenden Stand. |
| Offen | Der verfügbare Nachweis deckt die Anforderung nur teilweise oder gar nicht ab. |
| Widerspruch | Das beobachtete Verhalten widerspricht der Anforderung. |
| Unbekannt | Material fehlt, der Auswerter scheitert oder die Fundstelle lässt sich nicht prüfen. |

Der Bericht zeigt die Anzahl je Urteil und die konkreten Szenario-IDs.
Ein unbekanntes Ergebnis bleibt sichtbar. Ein hoher Durchschnitt darf
ein kritisches Szenario nicht verdecken. Speichere Lauf, Revision,
Bewertungsregel samt Version, Modell, Fundstellen und Begründung getrennt
vom ursprünglichen Lauf. Ein neues Urteil überschreibt kein altes.
Die erste Auswertung läuft lokal auf synthetischen Beispielen. Später
gelten für Datenzugriff, Modellaufrufe und Kosten die Freigaben des Owners.

## Vertikale Schnitte

Jeder Schnitt liefert einen sichtbaren Nutzen vom Einstieg bis zum Ergebnis.
A, B und C können gleichzeitig beginnen. D braucht A und B, E braucht A,
F braucht C. G prüft das Zusammenspiel. Bei Änderungen an gemeinsamen
Einstiegspunkten bleiben die Ergänzungen klein und die Fachlogik in den
jeweils eigenen Modulen.

| Strang | Woran wir Fortschritt erkennen |
| --- | --- |
| Engine | Eine neue benannte Prüfung funktioniert ohne neuen fest programmierten Stationsnamen. Ein unabhängiger Nachweis erklärt die Sperre. Zwei Varianten lassen sich vergleichen. |
| Deploy Your Startup | Der Owner kann mit derselben Fabrik ein Feature liefern und ein Experiment bis zur begründeten Entscheidung führen. |

Die folgenden Aufträge beziehen sich auf den Factory Hub, seine
`AGENTS.md` und ADR 0004. Jeder Thread arbeitet auf einem eigenen Branch
in einem eigenen Worktree auf dem gemeinsamen Stand mit seinen Voraussetzungen.
Jeder Schnitt enthält echte Integrationsszenarien, bei sichtbaren Änderungen
Browserfälle und ein vorführbares Beispiel. Testdaten bleiben synthetisch.
Windmill-Tests mit gemeinsamem Workspace nacheinander ausführen oder
vollständig isolieren. Keine bezahlten Modellaufrufe und keine externen
Auslieferungen aus den Beispielen. Öffne je Schnitt einen Draft-PR und
nenne bestandene, fehlgeschlagene und übersprungene Checks.

### A · Eigene Prüfstation vom Entwurf bis zum Lauf

```text
Setze im startup-factory-hub Schnitt A aus docs/factory-engine-plan.md
nach ADR 0004 und den gemeinsamen Vorgaben des Plans um.
Als Owner möchte ich eine weitere echte Prüfung unter eigener ID und mit
eigenem Namen einfügen, in der Fabrik sehen und ausführen. Liefere den Weg von
der v1-Konfiguration über Vorschau, gespeicherten Graph, Windmill-Job und
echte Besuche bis zur klickbaren Maschine. Nutze als Beispiel „Leeren Zustand
prüfen“ mit ID empty_state und Aktion checks.empty_state vor der
abschließenden Prüfung. Nimm die Verdrahtung der Standardlinie aus dem
generischen Pfad. Trenne ID, Rolle, Art, erlaubte Ergebnisse, Ziel und
Anzeige. Diese Trennung muss auch umbenannte Stationen und mehr als eine
zusätzliche Prüfung tragen. Nutze dieselbe aufgelöste Linie für die Ausführung
und die bestehenden Ansichten. Behalte das bestehende Rendering. Schaffe einen
allgemeinen Pfad für Agent, Mensch und Skript, den auch die zweite Linie
benutzen kann. Achte auf stabile IDs, gültige Ziele und begrenzte Rückwege.

Zeige Erfolg, Fehlschlag mit Nacharbeit, fehlende Aktion vor dem ersten
Modellaufruf und eine unzulässige Abkürzung um die Freigabe. Alte v1-Linien
und laufende Versuche bleiben bedienbar. Liefere Beispiel und Browserfall für
Vorschau und tatsächlichen Verlauf. Du verantwortest line.py,
factory_config.py, contracts.py, flow.py, execution.py sowie factory-view.js
und run-status.js. Übergib den integrierten Graph und einen Beispielaufruf an
D und E.
```

### B · Warum die Übergabe blockiert ist

```text
Setze im startup-factory-hub Schnitt B aus docs/factory-engine-plan.md
nach ADR 0004 und den gemeinsamen Vorgaben des Plans um.
Als Owner möchte ich zu einem roten Lauf die genaue fehlgeschlagene
Pflichtprüfung samt Revision sehen und nach einer Korrektur nur das neu
geprüfte Ergebnis erhalten. Kapsle die Nachweise in worker.py, delivery.py und
einem eigenen Modul. Verwende den bestehenden Stationsbesuch als Datenquelle.
Ergänze die bestehende Prüfdetailansicht um eine kompakte Erklärung mit
Aktion, Exit-Code, Bericht, Stand und möglicher nächster Aktion. Zeige keine
geheimen Daten oder ungefilterte Ausgaben. Lass die Linienstruktur und die
allgemeinen Renderer aus A unverändert.

Zeige in einem temporären Git-Projekt Agent meldet Erfolg bei Exit 1, Exit 0
mit fehlerhaftem, altem oder vollständig übersprungenem JUnit-Bericht, neuer
Commit mit altem Beleg und einen erfolgreichen zweiten Versuch. Kein
fehlerhafter Fall darf ausliefern. Teste den echten Worker und den sichtbaren
Grund im Browser. Halte die Nachweise für den Scorer lesbar, ohne ein zweites
Protokoll einzuführen.
```

### C · Fehlende Anforderungsnachweise finden

```text
Setze im startup-factory-hub Schnitt C aus docs/factory-engine-plan.md
nach ADR 0004 und den gemeinsamen Vorgaben des Plans um.
Als Owner möchte ich einen abgeschlossenen Lauf auswerten und sehen, welche
freigegebenen Szenarien trotz grüner Tests offen bleiben. Liefere eine
getrennte, nur lesende Auswertung mit versionierter Bewertungsregel, lokal
aufrufbarem Einstieg und einem in der Factory erreichbaren Bericht. Nutze den
Suchfall oben. Unterscheide objektive Daten vom optionalen Modellurteil. Zeige
Szenario-ID, Urteil, Fundstelle und Begründung. Prüfe erfundene oder fehlende
Belege und den Ausfall des Auswerters. Kein Urteil verändert Freigaben, Lauf
oder Veröffentlichung. Verwende eine lokale Testgegenstelle für Modelltests
und kennzeichne Beispieldaten.

Besitze das Auswertungsmodul, eigene Tests und eine separate Berichtsansicht.
Verwende vorhandene Laufdaten, keine Abhängigkeit von A oder B. Liefere einen
dokumentierten Aufruf und ein Beispielergebnis für F.
```

### D · Linie im Designer ändern und im Lauf wiedererkennen

```text
Setze im startup-factory-hub Schnitt D aus docs/factory-engine-plan.md
nach ADR 0004 und den gemeinsamen Vorgaben des Plans um.
Nach A und B. Als Owner möchte ich die zusätzliche Prüfstation im Designer
auswählen, anordnen, benennen, speichern und vor dem Start die echte Linie
sehen. Nutze den gemeinsamen Graph und die Nachweise. Auch Coach-Vorschläge
gehen durch dieselbe Validierung. Eine laufende Linie bleibt nach Bearbeitung
stabil. Zeige Prüfung, Ablehnung einer Umgehung, Rückweg und Erfolg im Browser
mit echter Ausführung. Löse verbleibende hart codierte Annahmen im Designer
und der Darstellung, erhalte alte Links, Zoom, Animation und die mobile
Ansicht. Zeige die Beispiele aus A und B zusammen.
```

### E · Ein Produktexperiment durch dieselbe Fabrik führen

```text
Setze im startup-factory-hub Schnitt E aus docs/factory-engine-plan.md
nach ADR 0004 und den gemeinsamen Vorgaben des Plans um.
Nach A. Als Owner möchte ich für eine zweite Linie ein Erfolgskriterium
festlegen, eine Beobachtung erfassen und entscheiden, ob ich weitermache.
Nutze die bestehende Sprowi-Messlogik, denselben Kern und dieselbe
Fabrikansicht. Beispiel mit zehn vereinbarten Versuchen und drei gewünschten
Aktionen. Zeige zuerst zu wenige Daten, dann ein auswertbares Ergebnis und
eine menschliche Entscheidung. Die Zahl ist ein Beispiel und bleibt
konfigurierbar. Die Linie erzeugt weder Branch noch PR oder Deployment. Kein
Sonderzweig nach Liniennamen in der Engine. Belege Start, Abbruch, Fortsetzung
und Abschluss in einem Browsertest. Dokumentiere verbleibende Kopplungen.
Nutze eigene Module für den Produktablauf, stimme den Einstieg mit D ab.
```

### F · Zwei Review-Varianten vergleichen

```text
Setze im startup-factory-hub Schnitt F aus docs/factory-engine-plan.md
nach ADR 0004 und den gemeinsamen Vorgaben des Plans um.
Nach C. Als Owner möchte ich anhand desselben Suchfalls sehen, ob eine bessere
Review-Anweisung einen Unterschied macht. Liefere einen ausführbaren lokalen
A/B-Vergleich samt Ansicht in der Factory. Nutze feste Git-Stände, dasselbe
Modell, dieselben Limits und dieselbe Scorer-Version. Isoliere Wiederholungen
und verwende einen zurückgehaltenen Verhaltenstest. Zeige pro Aufgabe echte
Messwerte, unbekannte Kosten, Fehlalarme und Abbrüche. Zeige auch den Fall,
dass nur der Score steigt. Keine automatische Übernahme, keine externen
Aktionen aus Versuchsläufen. Kennzeichne den Unterschied zwischen einer
reproduzierbaren Demo mit lokaler Modellgegenstelle und einer empirischen
Aussage über echte Modelle.
```

### G · Zusammenspiel und vorführbare Factory

```text
Setze im startup-factory-hub Schnitt G aus docs/factory-engine-plan.md
nach ADR 0004 und den gemeinsamen Vorgaben des Plans um.
Nach A bis F. Integriere alle Schnitte in einem separaten Worktree. Zeige in
einer isolierten lokalen Factory mit synthetischen Projekten alle sechs Fälle
über dieselbe Navigation. Belege jeden Schritt mit einem reproduzierbaren
Einstieg, einer Ansicht aus der laufenden App und den tatsächlichen
Testergebnissen. Prüfe die vorhandene Feature-Linie, die zweite Linie, alte
Versuche, eine umbenannte Station, fehlgeschlagene Nachweise und ausdrücklich
deaktivierte Veröffentlichung. Registriere neue Tests und dokumentiere die
Demo. Erst nach dieser Prüfung eine Landingpage-Vorschau aus den belegten
Funktionen ableiten.
```

## Nachprüfung nach v2026.12.13.19

Die erste Abnahme hat einzelne Demonstrationen zusammengezählt. Dabei fiel
weder die Lücke zwischen zusätzlicher Pflichtprüfung und Auswertung noch
der Wechsel der Testumgebung beim Review-Vergleich auf. Für die nächste
Abnahme muss derselbe Lauf die folgenden Grenzen durchlaufen.

| Bereich | Nachweis für die Abnahme | Gegenprobe |
| --- | --- | --- |
| Linie und Anzeige | Geänderte Stations-ID durch Konfiguration, Vorschau, Windmill, tatsächlicher Besuch und Verlauf | Eine fremde ID darf weder Freigabe noch Pflichtprüfung ersetzen. Ein alter Versuch behält seine Linie. |
| Prüfen und ausliefern | Zusatzprüfung und Endprüfung liefern getrennte Nachweise für den ausgelieferten Stand | Fehlgeschlagene, übersprungene und veraltete Prüfungen sperren die Übergabe. Nacharbeit macht alte Belege ungültig. |
| Auswertung | Der Owner kann aus einem abgeschlossenen Lauf lokal einen neuen Bericht mit Quellen für beide Prüfungen erzeugen. Frühere Berichte bleiben lesbar. | Ein Testmarker allein belegt kein Produktverhalten. Fehlende Daten und andere Revisionen bleiben erkennbar. Kein Modellaufruf oder Schreibzugriff auf das Projekt. |
| Tatsächliche Änderungen | Im Monitoring führen die Versuche desselben Auftrags zu ihren Läufen. Verlauf, Nacharbeit und gemessene Zeit bleiben überprüfbar. | Verschiedene Aufträge, fehlende Zeitwerte und offene Versuche dürfen keine scheinbare Verbesserung erzeugen. |
| Gemeinsame Vorführung | Eine lokale Hub-Adresse für eigene Prüfung, Nacharbeit, Experiment, Auswertung und Vergleich mit unabhängigem Verhaltenstest | Ein höherer Score allein ändert weder Linie noch Freigabe. Daten aus der Vorführung bleiben von echten Aufträgen getrennt. |

Vor der Veröffentlichung prüfen wir den integrierten Stand nochmals gegen
[ADR 0004](adr/0004-factory-engine.md) und die Gegenproben. Zum Abschluss
gehören auch der Versionsabgleich des laufenden Hubs und ein separat
autorisierter Wiederholungslauf. Eine offene Freigabe bleibt als solche
sichtbar. Ein neuer Versuch sagt erst nach Messung etwas über sein Ergebnis
aus. Benchmark und Beobachtung eines einzelnen Auftrags bleiben getrennt.
