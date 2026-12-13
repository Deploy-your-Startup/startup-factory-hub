# Review-Varianten am Suchbeispiel vergleichen

Im [integrierten Suchrundgang](../demos/engine-search/README.md) öffnest du
den Vergleich direkt im abgeschlossenen Suchlauf. Der Versuchsrunner verwendet
dessen freigegebenen Plan und lokalen Lieferstand. Windmill bedient beide
Berichte über den gleichen Hub wie Designer, Nacharbeit und Produktexperiment.

Bei älteren Berichten ohne eigenen Lieferstand gleicht der Hub den
Startcommit der regulären Aufgaben und beider Varianten mit dem
ausgelieferten Commit ab. Die Kontrolle für Fehlalarme beginnt absichtlich
mit einer reparierten Variante. Auch dort müssen beide Seiten vom selben
Stand starten. Ein alter positiver Score zählt JUnit-Markierungen.
Das Ergebnis des unabhängigen Verhaltenstests steht daneben.

Die eigenständige Demo braucht Python 3.12, Git, Node und die
Entwicklungsabhängigkeiten.

```sh
uv venv --python 3.12
uv pip install -r requirements-dev.txt
PYTHONPATH=. .venv/bin/python tests/native/review_comparison_demo.py
```

Der Befehl erzeugt je Start ein neues Verzeichnis unter
`.local/demo/review-comparison-*/`. Er gibt zuerst den Pfad zum gespeicherten
Bericht aus und dann die Loopback-Adresse des abgeschlossenen Suchlaufs.
Öffne diese Adresse. Unter **Anforderungsnachweise** siehst du, wie die
ursprüngliche Prüfung trotz grüner Tests den Leerzustand offen lässt.
Schließe den Bericht und wähle **Review-Varianten vergleichen**. Der Workspace
`review-comparison-demo` läuft auf einem eigenen dynamischen Port mit
synthetischen Daten. Der unveränderte Hub-Server bedient die ausgelieferte
Factory-Oberfläche. Ein lokaler Windmill-Transportersatz ruft die echten
Factory-Aktionshandler auf. Beende die Demo mit Strg+C.

## Was die Wiederholungen zeigen

Jedes Paar beginnt auf demselben festgelegten Git-Stand. Basis, freigegebener
Plan und Aufgabenkandidaten werden mit vollständigen SHAs gegen feste Werte
geprüft. Pro Versuch wird ein Git-Klon ohne Remote verwendet. A enthält die
bestehende Review-Anweisung. B ergänzt die Forderung nach einem Testbeleg oder
einem konkreten Befund je freigegebener Szenario-ID. Beide Arme schicken ihre
Anweisungen mit demselben Antwortformat an dieselbe Modellgegenstelle. Limits,
Startaufgabe und Scorer `requirement-evidence` v2 sind identisch. Jede Aufgabe
läuft zweimal je Arm, erst A/B und dann B/A. Die modellgesteuerte Review-Antwort
entscheidet, ob eine vorgegebene lokale Nacharbeit ausgeführt wird. Das Modell
kann dabei weder Befehle ausführen noch eine Änderung erfinden.

Die Projektprüfung erzeugt einen frischen, revisionsgebundenen JUnit-Beleg.
Der Score zählt markierte Szenario-IDs aus bestandenen Tests. Der Bericht
zeigt das Urteil der Bewertungsregel daneben. Den zurückgehaltenen Verhaltenstest
führt die Versuchsanordnung separat aus, nachdem Review und Nacharbeit
abgeschlossen sind. Nur die beiden Abnahmekriterien aus dem freigegebenen
Plan gehen an das Review. Ein behaupteter Verhaltensfehler zählt als
Fehlalarm, wenn der unabhängige Test das betreffende Szenario auf der vom
Review gesehenen Revision bestätigt.

| Aufgabe | Beobachtung bei der lokalen Gegenstelle |
| --- | --- |
| Fehlender Leerzustand | B löst eine Nacharbeit aus. Der unabhängige Test für `SEARCH-EMPTY` besteht anschließend. |
| Schwache Prüfung für den Leerzustand | B ordnet beiden IDs einen bestandenen Projekttest zu. Der zusätzliche Test prüft den Rückgabetyp und `SEARCH-EMPTY` schlägt im unabhängigen Test weiter fehl. Bei diesem Ergebnis bleibt A die bestehende Anweisung. |
| Leerzustand funktioniert bereits | B meldet einen Verhaltensfehler. Der unabhängige Test bestätigt den Leerzustand schon am Eingangscommit. Der Befund zählt als Fehlalarm. |
| Lokaler Modellausfall | Der HTTP-Dienst antwortet für beide Varianten mit 503. Die Oberfläche zeigt den Abbruch und behält die bis dahin gemessenen Daten sichtbar. |

Im Bericht stehen pro Wiederholung die Ausführungszeit inklusive Bewertung,
die separat gemessene Scorer-Zeit, Review-Aufrufe, Befunde, Fehlalarme,
Nacharbeit, Projektprüfungen, Revisionen und Ergebnisse des unabhängigen Tests.
Die Modellgegenstelle besteht aus deterministischen Regeln ohne Nutzungs- oder
Preisdaten. Tokens und Kosten bleiben deshalb unbekannt. Die Demo zeigt, wie die
Versuchsanordnung Entscheidungen prüfbar macht. Eine empirische Aussage über
echte Modelle setzt getrennte Wiederholungen mit einem echten, konstant
versionierten Modell und gemeldeten Nutzungsdaten voraus.

Der Vergleich speichert einen eigenen Bericht. Die Freigabe und der Abschluss
des ursprünglichen Suchlaufs bleiben gültig. Über eine Übernahme entscheidet
der Owner. In Versuchsklonen gibt es keine Git-Remotes oder
Veröffentlichungsstationen.

## Aufrufe für die Integration

```sh
# Bericht erzeugen und beenden
PYTHONPATH=. .venv/bin/python tests/native/review_comparison_demo.py --no-serve
# Reale Worker-Prüfungen, Git, Bericht und Aktionshandler
.venv/bin/python -m pytest -q tests/native/test_review_comparison.py
# Ausgelieferte Oberfläche auf Desktop und Mobil mit Chromium
npm ci
npx playwright install chromium
npm run test:review-comparison
```

Der Browserlauf schreibt `review-comparison-result.json`,
`review-comparison-overview.png`, `review-comparison-desktop.png` und
`review-comparison-mobile.png` nach
`.local/demo/`. Für die Integration kann derselbe Demo-Aufruf im integrierten
Checkout verwendet werden. Die Vorschau verwendet die normale Aktion
`run_review_comparisons` aus `windmill/actions.json`. Sie liest
`$FACTORY_DATA/review-comparisons/<Lauf-ID>/*.json` für den abgeschlossenen
Suchlauf und dessen freigegebenen Plan. Der
Versuchsrunner liest die Szenario-IDs direkt aus dem JUnit-Nachweis des
Workers. Das Review erhält die freigegebenen Kriterien und den Unterschied
zwischen Basis und Liefercommit. Interne Planungsdateien bleiben außen vor.
