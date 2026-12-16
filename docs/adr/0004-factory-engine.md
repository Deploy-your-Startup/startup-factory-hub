# ADR 0004 · Ein wiederverwendbarer Kern für Produktionslinien

Entscheidung vom 13. Dezember 2026. Ergänzt [ADR 0002](0002-factory-hub.md)
und [ADR 0003](0003-startup-delivery.md). Die [Standardlinie](../station-contracts.md)
verbindet feste Rollen mit konfigurierbaren Prüfstationen.

## Entscheidung

Wir entwickeln die Engine als abgrenzbaren Teil des Factory Hubs. Deploy
Your Startup bleibt das erste Produkt, an dem wir sie erproben. Eine später
eigenständig nutzbare Open-Source-Engine ist das Ziel. Ein eigenes Repository,
ein zusätzlicher Dienst und eine zweite Oberfläche wären heute verfrüht.

- **Deploy Your Startup** verantwortet Portfolio, Sprowi, Vorlagen,
  Produktexperimente, Wahl der Auslieferung und Betrieb. Hier legen wir fest,
  welche Freigaben, Prüfungen und Reviews ein Feature benötigt.
- **Die Engine** validiert die Linie, setzt diese Anforderungen durch,
  führt Stationen aus und hält Entscheidungen und Nachweise fest. Windmill
  bleibt der erste Ausführer. Der Kern kennt die Art einer Station und ihre
  erlaubten Ergebnisse. Der Name einer Station gibt ihr keine Rechte.
- **Designer und Fabrikansicht** teilen sich mit der Ausführung die aufgelöste
  Linie. Die Vorschau zeigt Möglichkeiten, der Lauf zeigt echte Besuche,
  Wartezeiten und Übergänge. Dieselbe Zeichnung funktioniert auch mit einer
  anders benannten Prüfstation.

Die erste Bewährungsprobe ist die bestehende Feature-Linie. Die zweite ist
ein kleines Produktexperiment mit einer vorab vereinbarten Messregel, einer
Beobachtung und einer Entscheidung des Owners. Eine Auslagerung prüfen wir,
wenn beide Linien mit demselben Kern laufen und ein Beispiel ohne Portfolio
und Sprowi auskommt.

## Was aus dem Kern verschwinden soll

Heute bestimmt [line.py](../../windmill_factory/line.py) Reihenfolge und
Namen, [flow.py](../../windmill_factory/flow.py) baut eigene Windmill-Zweige
für die Feature-Linie und [factory-view.js](../../static/factory-view.js)
kennt unter anderem die Namen für Freigabe und Raketenbau. Das erschwert
eine zweite Linie. Wir ziehen diese Annahmen in die jeweilige Linienvorlage
und ihre Regeln. Die Engine prüft vor dem Start, dass kein erreichbarer
Auslieferungspfad Pflichtstationen umgehen kann.

| Baustein | Wer entscheidet? | Was zählt als Nachweis? |
| --- | --- | --- |
| Agent | Das Modell schlägt eines der zugelassenen Ergebnisse vor. Die Engine prüft es. | Eingaben, Ergebnis und betroffener Stand |
| Skript | Der Worker führt die freigegebene Aktions-ID aus dem Projektvertrag aus. | Aktion, Stand, Exit-Code und bei vereinbartem Bericht dessen frischer, gültiger Inhalt |
| Mensch | Eine berechtigte Person entscheidet über die konkrete Vorlage. | Entscheidung für den vorgelegten Plan und Stand |
| Übergang | Die Engine ordnet das geprüfte Ergebnis einer erlaubten Kante zu und kontrolliert die Limits. | Besuch, Ergebnis, gewählte Kante und verbleibende Versuche |

Eine Aktion wird durch ihre Implementierung bestimmt. Ein Name wie
`verify`, ein Icon oder ein Prompt darf einem Agenten weder Schreibrechte
noch die Befugnis geben, einen Skripterfolg oder eine Freigabe zu erzeugen.
Bei fehlender Aktion, unbekanntem Ergebnis oder ausgeschöpfter Nacharbeit
stoppt die Linie sicher. Frei formulierbare Bedingungen können als Aufgabe
einer Agentenstation dienen. Für verbindliche Übergänge gelten ausschließlich
die geprüften Ergebnisse.

## Was bei der Auslieferung erhalten bleibt

1. Der Hub löst Vorgaben, explizite Abwahlen und `factory-interface.yaml`
   je Versuch auf. Linienstruktur, Aktionen, Rechte und Basiscommit stehen
   für diesen Versuch fest. Modellwechsel für spätere Besuche bleiben im
   Verlauf sichtbar. Bestehende Läufe behalten ihren bisherigen Stand.
2. Meldet der Agent Erfolg und der Prozess liefert Exit-Code 1, ist die
   Prüfung fehlgeschlagen. Dasselbe gilt bei Exit-Code 0 und einem
   vereinbarten JUnit-Bericht mit Fehlern, ohne ausgeführte Tests oder
   ohne frischen Bericht. Die [Prüfung](../../windmill_factory/worker.py)
   bleibt unabhängig vom Modell. Nacharbeit ist begrenzt.
3. Ein geänderter Kandidat braucht neue Prüfungen und die geforderten
   unabhängigen Reviews. Nur der belegte Commit darf ausgeliefert werden.
   Ein erneuter Übertragungsversuch verwendet denselben Commit. Abgewählte
   Veröffentlichungen bleiben aus, auch bei Wiederholungen und im Designer.

## Verhältnis zur Open Factory Spec

Stand 16. Dezember 2026. Wir behalten unser `factory.yaml` und den
Projektvertrag `factory-interface.yaml`, jeweils in Version 1. Das Feld
`schemaVersion: "0.2.0"` der [Open Factory Spec](https://github.com/warpdotdev/open-factory-spec/blob/main/SPEC.md)
würde eine andere Syntax und Ausführungssemantik versprechen. Wir geben es
daher nicht aus. Bestehende Projekte brauchen keine OFS-Migration.

Die [Blueprints](https://github.com/warpdotdev/open-factory-spec/blob/main/docs/blueprints.md)
bieten ein gutes Modell für Stationen, Übergänge und menschliche Entscheidungen.
Eine Produktabnahme kann als Gate über einer geprüften Lieferung beschrieben
werden. Ihre Antwort gilt nur für den gezeigten Commit. Der Hub trennt die
Anzeige eines PR-Links von der Berechtigung, diesen PR zu verändern.
Beschreibende Stage Outputs allein legen weder den Typ eines Bildpaars
noch die Lebensdauer einer interaktiven Vorschau fest. Diese fachlichen
Anforderungen gehören in den Hub und den Projektvertrag.

### Was wir von Hooks übernehmen

[OFS 0.2.0](https://github.com/warpdotdev/open-factory-spec/blob/main/SPEC.md#hook-sources-and-enforcement)
ordnet Hook-Quellen und schützt Factory-Vorgaben vor dem Entfernen durch
Worker. Worker können ihre geerbte Liste explizit leeren. Wir übernehmen
als Entwurfsregeln die Trennung von optionalen Stationsvorgaben und
verbindlichen Regeln sowie die Prüfung der Quelle vor Ausführung.
Eine Deklaration verleiht keine Rechte. Für einen künftigen Import müssen
Reihenfolge, explizite Abwahl und zwingende Vorgaben separat geprüft werden.

Das Hook-Profil der jeweiligen Runtime bestimmt Ereignisse, Nutzdaten,
Befehle und Freigaben. Damit garantiert ein Hook allein keine bestandene
Pflichtprüfung am Liefercommit. Unsere festen Aktionen, Exitcodes und
gebundenen Nachweise bleiben maßgeblich. Ein unbekanntes Pflichtprofil
blockiert die Ausführung. Ein Feld wie `x-dys` könnte die Darstellung
beschreiben, garantiert aber keine portable Ausführung.

Wir trennen daher das Eingabeformat von der aufgelösten Linie. Ein späterer
OFS-Importer kann dieselbe Linie erzeugen. Von ihr lesen Windmill,
Designer und Rendering. Unbekannte Pflichtfunktionen müssen vor dem Start
einen verständlichen Fehler liefern. Ein Export muss Verluste ausweisen und
bei fehlenden Garantien die Ausgabe als ausführbare Linie verweigern.

**Wann wechseln?** Wir prüfen einen Wechsel, sobald dieselben ausführbaren
Szenarien über beide Eingabeformate dieselben erlaubten Übergänge,
Blockaden, Nachweise und Auslieferungsentscheidungen ergeben. Dazu gehören
auch alte Freigaben, ein geänderter Commit und deaktivierte Veröffentlichung.
Bis dahin pflegen wir ein Eingabeformat. Eine zweite Runtime oder ein eigener
öffentlicher Standard würde den Prüfaufwand heute verdoppeln.

## Wie die Factory lernt

[Scorer](https://github.com/warpdotdev/open-factory-spec/blob/main/docs/scorers.md)
bewerten abgeschlossene Arbeit anhand belegbarer Kriterien.
[Benchmarks](https://github.com/warpdotdev/open-factory-spec/blob/main/docs/benchmarks.md)
vergleichen Varianten an denselben Aufgaben. Bewertungen bleiben vom
Auslieferungspfad getrennt. Sie können einen Änderungsvorschlag begründen.
Die Übernahme entscheidet der Owner nach einem Vergleich. Ob ein Produkt
Menschen hilft, messen wir separat an ihrem Verhalten.

[Beispiel und Arbeitsaufteilung](../factory-engine-plan.md)

## Nachprüfung der Engine

Nach der ersten Auslieferung fehlte eine Verbindung zwischen zusätzlichen
Prüfstationen und dem Bericht. Ein unabhängiger Verhaltenstest zeigte zudem,
dass auch ein fachlich unzureichender Test das richtige Szenario nennen kann.
Deshalb trennt die zweite Bewertungsregel die Zuordnung zur Quelle vom
fachlichen Urteil. Sie berücksichtigt nur die letzte vollständige Folge von
Prüfungen und Reviews für den betreffenden Stand. Eine echte Wiederholung
bleibt ein eigener Versuch mit Vorgänger, Git-Basis und Einstiegspunkt.
Für die Beurteilung einer Regeländerung bleibt der kontrollierte Vergleich
mit unabhängigem Verhaltenstest erforderlich.

Die mitgelieferte Linienvorlage in `factory.yaml` enthält Reihenfolge,
Rollen, Abzweigungen, Wiederholungslimits und Anzeige der Feature-Linie.
Die Konfiguration eines Projekts darf Stations-IDs ändern. Der Hub weist
die zugehörigen Operationen aus der vertrauenswürdigen Vorlage zu.
Ein Projekt erhält durch eine Umbenennung keine neuen Schreibrechte.
Git-Zugriffe, Prüfung, Freigabe und Übergabe bleiben ausführbarer Code.
Das Hinzufügen einer neuen Art von Operation erfordert weiterhin eine
Implementierung im Hub. Eine vorhandene Prüfung zu verdrahten oder eine
Station umzubenennen erfordert keine Änderung des Ausführers.
