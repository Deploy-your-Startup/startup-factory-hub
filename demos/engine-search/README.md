# Suche mit echten Windmill-Läufen vorführen

Zwei Beispielfabriken zeigen den Designer, eine eigene Prüfstation, die
Nacharbeit nach einem fehlgeschlagenen JUnit-Bericht, Anforderungsnachweise,
einen Vergleich von Review-Anweisungen und ein Produktexperiment. Git-Projekte,
Pläne und Modellantworten sind synthetisch. Windmill führt die Produktionslinien
und Worker-Jobs aus. Der lokale Versuchsrunner speichert den Vergleich zum
abgeschlossenen Suchlauf im selben Workspace.
Der Browser verwendet den normalen Hub und dessen lokale Anmeldung.

## Starten

Docker Compose mit Unterstützung für `!override` und Python 3 müssen verfügbar
sein. Aus dem Factory-Hub-Checkout ausführen:

```sh
demos/engine-search/run.sh seed
demos/engine-search/run.sh links
```

Der erste Aufruf baut die Images mit den Dockerfiles des Hubs, startet das
Compose-Projekt `factory-engine-search` und installiert den gleichnamigen
Windmill-Workspace. Beide Worker und PostgreSQL verwenden ein internes Netz.
Die Oberfläche ist auf [127.0.0.1:18863](http://127.0.0.1:18863/) erreichbar.
Der Hub liest den eingeschränkten UI-Schlüssel serverseitig. Die ausgegebenen
Links enthalten lokale Lauf- und Fabrik-IDs der Demo.

`seed` erzeugt pro Aufruf einen gestoppten ersten Versuch, dessen abgeschlossenen
zweiten Versuch, einen Suchlauf für die Anforderungsnachweise und ein Experiment,
das auf die Entscheidung des Owners wartet. Dazu speichert es den
Anforderungsbericht und zwei Vergleichspaare je Aufgabe. Die Modellendpunkte
laufen nur während der Vorbereitung im Projektworker. Die Git-Repositories
haben keine Remote-Verbindung und die Produktionslinie ist ausdrücklich auf
lokale Übergabe eingestellt.

Für die Abnahme eines Release-Tags kann im Checkout dieses Tags
`ENGINE_SEARCH_INSTANCE=release` gesetzt werden. Das erzeugt ein eigenes
Compose-Projekt und schreibt nach `.local/engine-search-release/`. Dieselben
Einstellungen bei `seed`, `links`, `browser` und `stop` verwenden. Wenn die
Branch-Demo parallel läuft, für den Tag einen eigenen Loopback-Port und zwei
freie Subnetze setzen.

`ENGINE_SEARCH_PORT` ändert den Loopback-Port. Bei einem Konflikt mit bereits
vergebenen Docker-Subnetzen können `ENGINE_SEARCH_WORKER_SUBNET` und
`ENGINE_SEARCH_UI_SUBNET` auf freie IPv4-Subnetze gesetzt werden. Für bereits
verfügbare Images kann `ENGINE_SEARCH_PREBUILT=1` mit
`ENGINE_SEARCH_WINDMILL_IMAGE`, `ENGINE_SEARCH_WORKER_IMAGE`,
`ENGINE_SEARCH_CONTROL_IMAGE` und `ENGINE_SEARCH_UI_IMAGE` verwendet werden.
`demos/engine-search/run.sh stop` stoppt die Demo und erhält ihre Daten.

## Rundgang

1. Öffne den **Factory Hub** und wähle **Beispielfabrik · Suche und Nacharbeit**.
   Öffne über **Produktionslinien** die **Standardlinie**. **Suchhinweis bei
   null Treffern prüfen** liegt zwischen Umsetzung und abschließender Prüfung.
   Der erste Versuch im Verlauf zeigt weiterhin die ursprüngliche Bezeichnung
   **Leeren Zustand prüfen**.
2. Öffne den zweiten Versuch **Suchfunktion mit Nacharbeit**. Wähle
   **Suchhinweis bei null Treffern prüfen** und anschließend
   **Prozess anschauen**. Über **Stationsbesuch auswählen** lassen
   sich die erste fehlgeschlagene Prüfung und die bestandene Wiederholung
   öffnen. **Prüfnachweise** zeigt zweimal Exit-Code 0, den Fehler im ersten
   JUnit-Bericht, die Nacharbeit und die beiden geprüften Git-Stände. Wähle
   **Anforderungsnachweise** und **Jetzt lokal auswerten**. Die beiden
   bestandenen Prüfbesuche unter `empty_state` und `search_release_check`
   zeigen denselben freigegebenen Lieferstand und die zugeordneten Tests.
3. Öffne im Factory Hub **Beispielfabrik · Anforderungsnachweise** und
   dort im abgeschlossenen Suchlauf **Anforderungsnachweise**. Der ausgeführte
   JUnit-Test referenziert für **SEARCH-MATCH** die Testfunktion am geprüften
   Git-Stand. Für **SEARCH-EMPTY** fehlt ein zugeordneter Test.
   **Laufdaten** zeigt Prüfbesuch, Freigabe und Lieferstand.
4. Öffne im selben Suchlauf **Review-Varianten vergleichen**. Der lokale
   Vergleich zeigt unter anderem ein verbessertes Verhalten, nur einen
   gestiegenen Score, einen Fehlalarm und den Abbruch bei Modellausfall.
   **Versuchsaufbau und Review-Anweisungen** zeigt denselben Lieferstand wie
   der Anforderungsbericht. Der [Versuchsaufbau](../../docs/review-comparison.md)
   beschreibt den Score und den zurückgehaltenen Verhaltenstest.
5. Öffne im Verlauf von **Beispielfabrik · Suche und Nacharbeit** das
   **Produktexperiment**. Die erste Beobachtung zeigt **0 von 2**
   und **Zu wenige Daten**, die zweite **3 von 10** und **Ziel erreicht**.
   **Weitermachen und Lauf abschließen** bleibt für den Owner anklickbar.
   Über **Messung auswerten** sind beide Stationsbesuche sichtbar.

## Browserprüfung

```sh
npm ci
npx playwright install chromium
demos/engine-search/run.sh browser
```

Mit installiertem Chrome lässt sich `CHROMIUM_PATH` auf dessen ausführbare
Datei setzen. Der Browsertest öffnet beide Fabriken im laufenden Hub, folgt
dem Designer und den älteren Versuchen, prüft die beiden echten Besuche und
öffnet beide Berichte zum gleichen Lieferstand. Er speichert die Ansichten unter
`.local/engine-search/screenshots/`. Laufdaten und Links liegen unter
`.local/engine-search/data/`.

`demos/engine-search/run.sh experiment-test` erzeugt eigene Läufe über die
gleiche Oberfläche. Der Test prüft ungültige Eingaben, Abbruch, erneute
Beobachtung, die Owner-Entscheidung und die gespeicherten Windmill-Besuche.
Er lässt den vorbereiteten Demo-Lauf zur Entscheidung offen. Die Bilder und
Nachweise liegen unter `.local/engine-search/data/experiment-test/`.
