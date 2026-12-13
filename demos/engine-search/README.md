# Suche mit echten Windmill-Läufen vorführen

Die Beispielfabriken führen eine zusätzliche Prüfstation, eine Nacharbeit,
die Auswertung von Anforderungsnachweisen und ein Produktexperiment vor. Git-Projekte, Plan und
Modellantworten sind synthetisch. Windmill führt die Flows und Worker-Jobs aus.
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

`seed` erzeugt pro Aufruf zwei abgeschlossene Suchläufe und ein Experiment,
das auf die Entscheidung des Owners wartet. Danach gibt es die Links zu
diesem Durchgang aus. Die Auswahl älterer Läufe bleibt in der Oberfläche
verfügbar. Der Modellendpunkt läuft im Projektworker, bis die Suchläufe fertig und das Experiment vorbereitet sind. Die Git-Repositories haben keine Remote-Verbindung und verwenden lokale
Übergabe. Der separate Test-Workspace und das Kundenportfolio liegen außerhalb
des Demo-Projekts.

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

1. **Prüfstation im Designer** führt zur editierbaren Linie von
   **Beispielfabrik · Suche und Nacharbeit**. **Leeren Zustand prüfen** liegt
   zwischen Umsetzung und abschließender Prüfung.
2. **Prüfstation und Nacharbeit** öffnet den abgeschlossenen Lauf in der
   animierten Fabrik. **Leeren Zustand prüfen** und anschließend
   **Prozess anschauen** wählen. Über **Stationsbesuch auswählen** lassen
   sich die erste fehlgeschlagene Prüfung und die bestandene Wiederholung
   öffnen. **Prüfnachweise** zeigt für `checks.empty_state` die Exit-Codes
   1 und 0 sowie den jeweils geprüften Git-Stand. Bei älteren Hub-Ständen
   öffnet **Stationsausgabe öffnen** denselben kompakten Beleg im Reader.
3. **Anforderungsnachweise** öffnet den Lauf der zweiten Beispielfabrik.
   Im Lauf auf **Anforderungsnachweise** klicken. **SEARCH-MATCH** ist mit
   dem bestandenen JUnit-Test belegt, **SEARCH-EMPTY** bleibt offen.
   **Laufdaten** zeigt den ausgewerteten Prüfbesuch, den freigegebenen
   Planstand und `checks.test · Exit-Code 0`.
4. **Produktexperiment entscheiden** öffnet die Produktlinie derselben
   Beispielfabrik wie die Nacharbeit. Die erste Beobachtung zeigt **0 von 2**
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
Datei setzen. Der Browsertest klickt beide Besuche und den Bericht über die
laufende Oberfläche an. Er speichert die Ansichten unter
`.local/engine-search/screenshots/`. Laufdaten und Links liegen unter
`.local/engine-search/data/`.

`demos/engine-search/run.sh experiment-test` erzeugt eigene Läufe über die
gleiche Oberfläche. Der Test prüft ungültige Eingaben, Abbruch, erneute
Beobachtung, die Owner-Entscheidung und die gespeicherten Windmill-Besuche.
Er lässt den vorbereiteten Demo-Lauf zur Entscheidung offen. Die Bilder und
Nachweise liegen unter `.local/engine-search/data/experiment-test/`.
