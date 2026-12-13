# Anforderungsnachweise für einen abgeschlossenen Lauf

Öffne in der Fabrik einen abgeschlossenen Lauf der Standardlinie und wähle
**Anforderungsnachweise**. Der Bericht zeigt den freigegebenen Planstand,
die ausgewertete Revision, den Prüfbesuch, die bekannten Exit-Codes und die
Urteile pro Szenario. Bei mehreren Auswertungen kannst du die gespeicherten
Berichte auswählen.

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

## Bewertungsregel `requirement-evidence` v1

Die Regel liest `specs/feature/spec.md` am Commit der Freigabe und überprüft
deren gespeicherten Digest. Eine Überschrift wie
`#### Scenario: SEARCH-MATCH — Passender Eintrag` liefert die stabile ID.
Bei älteren Überschriften ohne explizite ID bleibt die Zeilennummer als
Referenz sichtbar und das Urteil unbekannt.

1. Bevorzugt liest die Regel die JUnit-Szenario-IDs aus dem strukturierten
   Prüfbesuch. Der Check muss zur eingefrorenen Aktion und zur geprüften
   Revision passen und einen gültigen, bestandenen Bericht verzeichnen.
   Als Fundstelle dienen Besuch, Aktion, Berichtspfad und Szenario-ID.
   Der ID-Eintrag belegt die aufgezeichnete Ausführung. Die fachliche
   Aussagekraft der Test-Assertions bleibt bei diesem Format offen.
2. Historische Prüfbesuche können stattdessen ein vollständiges ausführliches
   Protokoll einer direkt konfigurierten `pytest`-Aktion enthalten. V1 ordnet
   einfache, auf Modulebene definierte Testfunktionen über
   `test_scenario_search_match` zu und prüft Dateipfad und Zeile im Git-Objekt.
   Punkte und Bindestriche der ID werden zu Unterstrichen. Klassen- oder
   parametrisierte Tests, Shell-Wrapper und andere Runner benötigen für eine
   belastbare Zuordnung die strukturierten JUnit-Szenario-IDs.
3. **Belegt** steht für einen zugeordneten bestandenen Test. Bei einem
   vollständigen ausgewerteten Protokoll ohne passenden erfolgreichen
   Test bleibt das Szenario **offen**. Ein zugeordneter gescheiterter Test am
   geprüften Stand ist ein **Widerspruch**. Fehlen die Freigabe, ein lesbarer
   Nachweis oder seine Fundstelle, lautet das Urteil **unbekannt**. Ein
   offenes Szenario belegt keinen Fehler im Produkt.

Das optionale Modell kann die Aussagekraft eines verifizierten Testausschnitts
kommentieren. Ohne Ausschnitt ist ein JUnit-ID-Verweis allein keine Grundlage
für ein bestätigendes Modellurteil. Das Modell kann eigene Bewertungen und
Begründungen liefern. Positive Urteile und Widersprüche brauchen überprüfbare
Fundstellen zum jeweiligen Szenario.

## Suchbeispiel und Übergabe an F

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
| `SEARCH-MATCH` | Belegt | `fixture-verify / checks.test`, `results.xml` am geprüften Ergebniscommit |
| `SEARCH-EMPTY` | Offen | Freigegebener Plan, `specs/feature/spec.md:10` |

Für eigene Vergleiche enthält die JSON-Datei das Berichtsschema `1`. Für denselben
Vergleich `rule.id` und `rule.version` festhalten, `revision` und
`approved_revision` je Lauf speichern und `scenarios[].id` zuordnen.
`scenarios[].rule` und `scenarios[].model` enthalten jeweils `verdict`,
`reason` und `evidence`. `counts.rule` und das optionale `counts.model`
zählen `supported`, `open`, `contradiction` und `unknown`.
`example: true` kennzeichnet synthetische Daten. Der lokale
Suchlauf misst die Aussagekraft eines echten Modells nicht.
