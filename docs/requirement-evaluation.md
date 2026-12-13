# Anforderungsnachweise für einen abgeschlossenen Lauf

Öffne in der Fabrik einen abgeschlossenen Lauf der Standardlinie und wähle
**Anforderungsnachweise**. Mit **Jetzt lokal auswerten** speicherst du einen
Bericht ohne Modellaufruf. Der Bericht zeigt den freigegebenen Planstand,
die ausgewertete Revision, die Prüfbesuche, die bekannten Exit-Codes und
die Urteile pro Szenario. Bei mehreren Auswertungen kannst du zwischen den
gespeicherten Berichten wechseln.

## Lokal auswerten

Führe den Befehl im Factory-Hub-Checkout mit den Python-Abhängigkeiten des Hubs
aus. Die Umgebung benötigt lesenden Zugriff auf den Windmill-Workspace des Laufs
(`WM_BASE_URL`, `WM_WORKSPACE`, `WM_TOKEN`) und denselben Datenordner
(`FACTORY_DATA`) wie der Worker. Darin liest der Befehl die lokalen Git-Objekte.
In einer Container-Installation verwende dafür die eingebundene Worker-Umgebung.

```sh
.venv/bin/python -m windmill_factory.requirement_evaluation RUN_ID
```

Der Befehl gibt den Pfad zur neuen JSON-Datei unter
`$FACTORY_DATA/evaluations/RUN_ID/` aus. Die Factory liest diesen Ordner über
die zugangsgeschützte Windmill-Aktion `run_evaluations`. Freigabe, Laufdaten,
Git-Refs und Veröffentlichung behalten ihren Stand. Jede Auswertung erhält eine
eigene Datei.

Der optionale Modellauswerter verwendet einen explizit gewählten lokalen
OpenAI-kompatiblen Endpunkt ohne Zugangsdaten. Er erhält den Szenariotext und
höchstens kurze, aus dem geprüften Commit gelesene Testausschnitte. Ohne diese
Option findet die Auswertung vollständig im Hub statt. Ein Ausfall des
Endpunkts oder eine fehlende, erfundene oder unpassende Fundstelle ergibt ein
unbekanntes Modellurteil. Das Regelurteil bleibt sichtbar.

```sh
.venv/bin/python -m windmill_factory.requirement_evaluation RUN_ID \
  --model-endpoint http://127.0.0.1:8000/ --model local-evaluator
```

## Bewertungsregel `requirement-evidence` v2

Die Regel liest `specs/feature/spec.md` am Commit der Freigabe und überprüft
deren gespeicherten Digest. Eine Überschrift wie
`#### Scenario: SEARCH-MATCH — Passender Eintrag` liefert die stabile ID.
Bei älteren Überschriften ohne explizite ID bleibt die Zeilennummer als
Referenz sichtbar und das Urteil unbekannt.

1. Die Regel liest die aktuelle erfolgreiche Prüf- und Reviewfolge aus dem
   gespeicherten Ablauf, einschließlich zusätzlicher Prüfstationen. Jede
   Quittung muss zur eingefrorenen Aktion, zum Besuch und zum Liefercommit
   passen. Bei Läufen ohne Liefercommit müssen alle Prüfungen und Reviews
   denselben Git-Inhalt außerhalb der internen Stationsberichte geprüft
   haben. Bei fehlenden, ungültigen oder veralteten Quittungen lautet das
   Urteil **unbekannt**. Frühere Runden werden auch dann nicht herangezogen,
   wenn sie denselben Liefercommit geprüft haben. Fehlt bei einer Prüfung die
   Testfallliste, bleiben vorhandene Zuordnungen sichtbar. Szenarien ohne Fundstelle
   erhalten in diesem Fall das Urteil **unbekannt**.
2. Ein JUnit-Eintrag mit einer expliziten Szenario-ID belegt die aufgezeichnete
   Testausführung. Als Fundstelle dienen Besuch, Aktion, geprüfter Commit,
   Berichtspfad und Szenario-ID. Ohne nachprüfbare Testquelle bleibt das
   Szenario **offen**, auch bei einem bestandenen Test. Bei vorhandenen
   Python-Quellkoordinaten, etwa im pytest-Berichtsformat `xunit1`, prüft
   die Regel am Git-Stand, ob der lokalisierte Test die ID über
   `record_property("factory.scenario", "SEARCH-EMPTY")` meldet und eine
   Assertion enthält. Das Urteil **Test zugeordnet** weist die Ausführung
   und die ausdrücklich markierte Testquelle nach. Ob die Assertion die
   fachliche Anforderung vollständig prüft, bleibt zu beurteilen. Ist eine
   gemeldete Quellposition im geprüften Stand nicht nachprüfbar, lautet das
   Urteil **unbekannt**. Der Bericht behält den belegten Prüfbesuch.
3. Historische Prüfbesuche können ein vollständiges ausführliches
   Protokoll einer direkt konfigurierten `pytest`-Aktion enthalten. Die Regel ordnet
   einfache, auf Modulebene definierte Testfunktionen über
   `test_scenario_search_match` zu und prüft Dateipfad und Zeile im Git-Objekt.
   Punkte und Bindestriche der ID werden zu Unterstrichen. Klassen- oder
   parametrisierte Tests, Shell-Wrapper und andere Runner benötigen für eine
   belastbare Zuordnung die strukturierten JUnit-Szenario-IDs.
   Bei einem bestandenen historischen Test mit nachgewiesener Testquelle
   und Assertion lautet das Urteil **Test zugeordnet**. Hier beruht die
   Zuordnung auf dem Testnamen. Bei einem fehlgeschlagenen historischen
   Test zeigt der Bericht die Fundstelle und das Ergebnis **FAILED**.
   Das Urteil lautet **unbekannt**, weil das Protokoll nicht zeigt, ob die
   fachliche Assertion ausgeführt wurde. Ohne zugeordneten Test bleibt
   das Szenario **offen**.

Das optionale Modell vergleicht den verifizierten Testausschnitt mit der
Anforderung. Ein fachliches **Belegt** braucht ein separates Modellurteil
mit mindestens einer überprüfbaren Fundstelle aus einem zugeordneten
bestandenen Test. Einen fehlgeschlagenen historischen Test mit unklarem
Fehlergrund legt der Hub dem Modell nicht zur Bewertung vor.

## Suchbeispiel

```sh
PYTHONPATH=. .venv/bin/python tests/native/requirement_demo.py
# Automatischer Browserlauf mit Chromium
npm run test:requirements
```

Der erste Aufruf erzeugt ein neues synthetisches Git-Projekt und führt den
aufgelösten Graph von der Spezifikation über Freigabe, Umsetzung und
Projektprüfung bis zum Review und lokalen Abschluss aus. Modellstationen
verwenden eine lokale Gegenstelle. Anschließend öffnest du die ausgegebene Loopback-Adresse. Der zweite
Aufruf prüft dieselbe Factory-Oberfläche mit Chromium und legt
`example-result.json`, `report-desktop.png` und `report-mobile.png` unter
`.local/demo/` ab. Die Demo nutzt eine lokale Windmill-Transportgegenstelle
und echte Factory-Aktionshandler. Sie verwendet einen eigenen Datenordner.
Der Browserlauf verwendet die aktive virtuelle Python-Umgebung oder die
`.venv` des Checkouts. `FACTORY_TEST_PYTHON` kann einen abweichenden Interpreter
angeben.

| Szenario | Regelurteil | Fundstelle |
| --- | --- | --- |
| `SEARCH-MATCH` | Test zugeordnet | `fixture-verify / checks.test`, `results.xml`, `test_search.py:4` am geprüften Ergebniscommit |
| `SEARCH-EMPTY` | Offen | Freigegebener Plan, `specs/feature/spec.md:10` |

Für eigene Vergleiche enthält die JSON-Datei das Berichtsschema `1`. Für denselben
Vergleich dieselbe `rule.id` und `rule.version` verwenden. Version 1
wertete JUnit-Marker allein als **belegt**. `revision` und
`approved_revision` je Lauf speichern und `scenarios[].id` zuordnen.
`scenarios[].rule` und `scenarios[].model` enthalten jeweils `verdict`,
`reason` und `evidence`. `counts.rule.linked` zählt die zugeordneten Tests
pro Szenario. Das optionale `counts.model` zählt `supported`, `open`
und `unknown`. Das Feld `contradiction` bleibt für gespeicherte Berichte
und bestehende Auswertungen im Format erhalten.
`example: true` kennzeichnet synthetische Daten. Der lokale
Suchlauf misst die Aussagekraft eines echten Modells nicht.
