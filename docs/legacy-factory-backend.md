> Historische Dokumentation vor der Windmill-Migration. Für Betrieb und Architektur gilt die aktuelle README.

# Startup Factory MVP

Eine bedienbare Factory mit der ursprünglichen Fabrikgrafik. Repository verbinden, Modellanbieter hinterlegen, Feature beschreiben, geprüften Plan freigeben, Ergebnisse und Nacharbeit verfolgen und den Ergebnisbranch übertragen.

## Home: dein Fabrikgelände

Die Home-Ansicht verwendet dieselbe Fabrikgelände-Grafik wie der Abschluss von [deploy-your-startup.com/ai-factory](https://deploy-your-startup.com/ai-factory/). Jede vorhandene Factory erscheint als anklickbare Fabrik mit ihrem Namen und aktuellem Auftragsstatus. Offene menschliche Entscheidungen haben Vorrang vor laufender Arbeit; je Auftrag zählt der jüngste Versuch. Freie Plätze sind abgedunkelt und öffnen „Neue Factory“. Es werden keine Beispiel-Startups oder erfundenen Läufe angelegt.

Ein Klick auf eine Fabrik zoomt auf ihren Platz und öffnet den angezeigten aktuellen Lauf. Gibt es noch keinen Auftrag, öffnet sich die Konfiguration dieser Factory. Die Konfiguration bleibt über das Zahnrad im Drawer und das Fabrikschild im Lauf erreichbar. **← Home · Alle Factories**, **Home** im Drawer oder die Wortmarke führen zurück. Ohne gespeicherte Ansicht startet die Anwendung auf Home; die zuletzt gewählte Ansicht bleibt innerhalb der Browsersitzung erhalten. Auf kleinen Bildschirmen lässt sich das Gelände seitlich verschieben. Die Plätze sind per Tastatur erreichbar; bei reduzierter Bewegung entfällt der Zoom.


## Diese lokale Instanz

Die Anwendung läuft auf Port **8787**. `python3 scripts/open-local.py` öffnet den persönlichen Zugangslink. Alternativ den Inhalt von `.local/ui-token` in das Anmeldefeld einfügen. Der Browser speichert den Schlüssel nur für seine Sitzung.

In einer Docker-Sandbox muss der Port auf dem Host veröffentlicht sein:

```sh
sbx ports codex-private --publish 8787:8787/tcp
```

GeldSpur ist als lokaler Repository-Vorschlag hinterlegt. Jeder Lauf übernimmt ausschließlich einen Git-Commit; ungespeicherte Arbeitsdateien werden nicht übernommen. Der vorhandene Checkout bleibt unberührt.

## Fabrikoberfläche und Abgleich mit dem gemeinsamen Konzept

Die Oberfläche verwendet den Hallen- und Raketen-Renderer der veröffentlichten AI-Factory-Seite, angeschlossen an die echten Windmill-Läufe. Der linke Drawer enthält die Factories und ihre Aufträge. In der Produktionslinie stehen die zehn Stationen neben der Halle; die YAML-Leseansicht liegt je nach verfügbarer Breite daneben oder darunter. Allgemeine Modellzugänge und Integrationen sind über „Konfiguration“ unten im Drawer erreichbar. Die ursprüngliche Grafik bleibt als separate Referenzansicht erhalten.

Die Startseite konzentriert sich auf Auftrag, Status und Fabrik. Repository und Prüfkommandos sind über den Repository-Dialog in der Bearbeitungsansicht der jeweiligen Factory erreichbar. Ein Klick auf eine Station öffnet ihre Prozesse. Unter „Prozess anschauen“ lassen sich einzelne Stationsbesuche auswählen, auch frühere Besuche einer Nacharbeitsschleife. Eingangscommit, Ausgangscommit, Stationsresultat, Dauer und Jobausgabe gehören zum gewählten Besuch. Dateien und Gesamtdiff bleiben Ansichten des vollständigen Laufs. Modell und YAML werden bei bestehenden Läufen aus deren gespeicherter Konfiguration angezeigt; Kosten und Tokens heißen ausdrücklich „Nicht erfasst“.

Der [Vergleich mit Philipps Website und PRs](docs/vergleich-philipp.md) beschreibt Gemeinsamkeiten, Unterschiede und eine gemeinsame Zielarchitektur. Der PoC übernimmt damit noch nicht das `uses`-/`startup-interface.yaml`-Schema, Kostenbudgets, Versuchsreihen oder den T3/Kubernetes-Betrieb aus den Konzepten. Es gibt keine funktionslosen Regler für diese Möglichkeiten.

## Factories, Aufträge und Monitoring

Das Sidebar-Symbol oben links öffnet den Drawer. Bei geöffneter Seitenleiste verschwindet es aus dem Header; geschlossen wird über das Symbol in der Seitenleiste. Auf breiten Bildschirmen kann er neben der Halle sichtbar bleiben; auf kleinen Bildschirmen öffnet er als schließbare Navigation mit Escape-Unterstützung.

- **Factory auswählen:** die gesamte Factory-Schaltfläche mit Zahnrad öffnet die große Bearbeitungsansicht mit der vertrauten Halle. Ihre Aufträge erscheinen im Drawer darunter. Ein Klick auf einen Auftrag öffnet dessen gespeicherten Ablauf. Ein Auftrag beschreibt ein Ziel; ein erneuter Versuch über den Factory-Berater bleibt demselben Auftrag zugeordnet. Bereits getrennt angelegte Aufträge werden nicht nachträglich zusammengelegt. Frühere Versuche bleiben einzeln erreichbar. Auftragszeilen sind kompakt; lange Titel werden abgekürzt und als Tooltip vollständig angezeigt. Die Auftragsliste jeder Factory lässt sich zusammenklappen. Offene Versuchslisten bleiben beim Wechsel eines Versuchs und bei Statusaktualisierungen offen, auch auf kleinen Bildschirmen; der Aufklappzustand bleibt in der Browsersitzung erhalten.
- **Chats:** neben den Aufträgen im Drawer stehen die gespeicherten Beratungen der ausgewählten Factory. Titel, Prozess, Zeitpunkt und Ergebnisstatus helfen beim Wiederfinden. Ein Klick öffnet genau diesen Verlauf samt Antwort und Vorschlag; neue Nachrichten setzen ihn fort. Auch ältere Prozessberatungen werden gefunden. Über das Papierkorb-Symbol am Chat lässt sich ein Verlauf nach Bestätigung dauerhaft löschen. Das entfernt auch ungenutzte Vorschläge; Aufträge, Läufe und bereits übernommene Factory-Änderungen bleiben erhalten. Während der Agent in diesem Browser arbeitet, ist das Löschen gesperrt. Gespräche liegen auf dem Server, nicht nur im Browser; noch nicht gesendete Eingabeentwürfe bleiben während der geöffneten Browserseite pro Chat getrennt.
- **Neuer Auftrag:** im Drawer und über „Einen neuen Auftrag starten“ in der Factory-Konfiguration erreichbar; öffnet die Eingabe für die ausgewählte Factory. Wechsel zwischen Factories bewahrt deren Eingabeentwürfe innerhalb der Browserseite.
- **Erneut versuchen:** bei einem gestoppten oder abgeschlossenen Versuch denselben Auftrag manuell neu starten, ohne Beratung oder neuen Auftrag. Der neue Versuch übernimmt die Anfrage und geklärte Antworten, verwendet die aktuelle Factory/Modellkonfiguration und den aktuellen Stand des Ausgangsbranches und beginnt wieder bei der Planung. Frühere Codeänderungen bleiben im alten Versuch; sie werden nicht als neuer Ausgangsstand übernommen. Die Zähler starten bei null, dieselben automatischen Limits und eine neue Planfreigabe gelten weiterhin. Mehrfachklicks und wiederholte Anfragen nach einem Neustart öffnen denselben Nachfolgeversuch. Bei einem älteren Versuch steht „Aktuellen Versuch öffnen“. Aktive Jobs müssen zunächst beendet werden; eine geänderte Repository-Zuordnung verhindert das versehentliche Wiederholen auf einem anderen Repository.
- **Neue Factory:** Name vergeben, vorhandenes Repository auswählen oder später verbinden. Jede Factory bekommt eine eigene Kopie der Zehn-Stationen-Linie ohne zusätzliche projektbezogene Schreibfreigaben. Der MVP unterstützt weiterhin die festgelegten Jobtypen und Übergänge.
- **Factory anpassen:** über die Factory-Schaltfläche im Drawer. Die schräge Halle nutzt zunächst die gesamte Breite. Direkt unten links im Canvas steht die Chateingabe mit Modellauswahl. Beim Absenden wechselt die Ansicht animiert zu Chat links und einer Draufsicht auf den Fabrikboden rechts. Dieselben Maschinen, Stationen und Übergänge bleiben erhalten; die Hauptlinie läuft in drei verbundenen Produktionsspalten, Nacharbeit und Stopp liegen in einem eigenen Bereich darunter. „Fabrikübersicht“ kehrt zur schrägen Halle zurück, „Gespräch öffnen“ öffnet den Chat ohne eine Nachricht zu senden. Die Ansicht wird pro Factory in der Browsersitzung gemerkt. Auf kleinen Bildschirmen stehen Chat und Fabrikboden untereinander; bei reduzierter Bewegung erfolgt der Wechsel ohne Animation. Geprüfte, noch nicht übernommene Vorschläge erscheinen direkt in der Grafik: geänderte Stationen grün, gemeinsame Änderungen am grün markierten Button „Factory-Eigenschaften“ oben rechts. Ein Klick öffnet Eigenschaften und Vorher-/Nachher-Werte und setzt den Prozesskontext für den Chat. Gemeinsame Limits und Schreibfreigaben sind auch bei den Stationseigenschaften einsehbar. Ungültige oder veraltete Vorschläge werden nicht als gültige grüne Vorschau gezeigt. Nach der Übernahme zeigt die Halle den gespeicherten Stand ohne offene Änderungsmarkierungen. „Factory-Eigenschaften“ oben rechts öffnet die gemeinsamen Einstellungen. Die bisherigen beiden Zugänge im Canvas entfallen; die Chateingabe „Was möchtest du verändern?“ funktioniert auch ohne vorhandenen Auftrag. Die Chateingabe erstreckt sich über die volle Breite, mit Sendepfeil direkt im Feld. Enter sendet, Shift+Enter fügt einen Zeilenumbruch ein. Direkt am Feld stehen die Modelle aller verbundenen Anbieter, nach Zugang gruppiert, zur Auswahl. Die Auswahl wird pro Gespräch gemerkt und nur für den Factory-Chat verwendet; die Modellkonfiguration neuer Aufträge bleibt unverändert. Neue Agentenantworten zeigen das verwendete Modell. „Modellliste aktualisieren“ lädt den Katalog erneut; bei einem nicht erreichbaren Katalog bleibt das verbundene Standardmodell verfügbar. Ein zwischenzeitlich geänderter Zugang muss vor dem nächsten Versand neu geladen werden. Prozesse werden direkt in der Grafik ausgewählt; eine zusätzliche Stationsleiste entfällt. Wünsche in natürlicher Sprache beschreiben; in der Vorschau erscheinen geprüfte Vorher-/Nachher-Änderungen und ein farbiger `factory.yaml`-Diff. Namen, Zuordnung zu bereits verbundenen Repositories, Prozess-Anweisungen, Limits und Schreibfreigaben lassen sich so ändern. Erst „Änderungen übernehmen“ speichert. Danach geht das Gespräch mit dem aktuellen Stand weiter. „Weitere Möglichkeiten → YAML selbst bearbeiten“ bleibt eine optionale Expertenansicht. Übernahme und Beratung wirken ausschließlich auf neue Versuche der betreffenden Factory. Bestehende Versuche behalten Repository, Modell und Konfiguration. Modellzugänge werden gemeinsam im Workspace verwaltet. Jeder KI-Prozess kann einen eigenen Zugang und ein eigenes Modell verwenden; die Oberfläche bietet dafür eine einzige Modellauswahl.
- **Konfiguration:** Windmill-Status und Zugang zur allgemeinen Konfiguration stehen ganz unten im Drawer. Hier lassen sich mehrere Modellanbieter verbinden, bearbeiten und ein Standard wählen. Der bestehende Modellzugang wird automatisch übernommen. Unter Integrationen lässt sich ein Slack-Bot-Zugang prüfen und speichern; Nachrichten und Slack-Rückfragen sind noch nicht aktiviert.
- **Modell pro KI-Prozess:** Station in der Factory-Grafik anklicken, ein Modell auswählen und speichern. Die einzige Auswahlliste gruppiert Modelle nach verbundenem Zugang. „Standard übernehmen“ verwendet den Workspace-Standard. Skript- und Menschenstationen haben keine Modellauswahl. Die Auswahl wird in der Factory-Konfiguration gespeichert; beim Start eines Versuchs werden Modelle und Zugänge je Station eingefroren. Änderungen gelten für neue Aufträge und neue Versuche, nicht rückwirkend für laufende. Bei einem offenen Chat-Vorschlag muss dieser erst übernommen oder ein neues Gespräch begonnen werden.
- **Monitoring:** alle Factories oder eine einzelne auswählen. Kennzahlen sind Anzahl der Aufträge/Versuche, Ergebnisse, aktive/wartende/gestoppte Versuche, Erfolgsquote, durchschnittliche Zeit bis zum Ergebnis, menschliche Eingriffe und menschliche Wartezeit. Die Prozesstabelle zeigt Dauer, Messabdeckung, Besuche, Fehler, Nacharbeit und Warteschlangenzeit.

Die Zeit bis zum Ergebnis reicht vom Beginn eines erfolgreichen Versuchs bis zum fertigen Ergebnisbranch und enthält Warteschlangen und menschliche Wartezeiten. Prozessdauer misst die reine Ausführung eines abgeschlossenen Stationsbesuchs. Die Erfolgsquote ist erfolgreiche / (erfolgreiche + gestoppte Versuche); offene Versuche zählen nicht zum Nenner. Menschliche Eingriffe zählen angenommene Antworten, Freigaben und Änderungswünsche; geerbte Antworten früherer Versuche zählen nicht erneut. Die Freigabe ist kein automatischer Job und hat keine eigene Ausführungszeit in der Prozesstabelle.

Fehlende historische Messwerte erscheinen als „Keine Messung“ beziehungsweise „—“. **n** zeigt die tatsächlich auswertbare Stichprobe. Historische menschliche Eingriffe werden nur bei ausreichenden gespeicherten Belegen ausgewertet; menschliche Wartezeit wird erst für neue Versuche ab dieser Version erfasst. Es gibt keine geschätzten Kosten, Tokens oder fiktiven Erfolgswerte.

Factories liegen in `.local/factory.sqlite`. Die einmalige Migration ordnet bestehende Projekte einer Factory zu, ohne gespeicherte Läufe umzuschreiben. Authentifizierte APIs: `POST /api/factories`, `POST /api/factories/{id}`, `GET /api/monitoring?factory_id=…`, `GET/POST /api/factory/config?factory_id=…`, `GET /api/factory.yaml?factory_id=…`. Neue Aufträge verwenden `POST /api/runs` mit `factory_id` und `task`. `POST /api/runs/{run_id}/retry` erzeugt einen manuellen Nachfolgeversuch innerhalb desselben Auftrags oder liefert den bereits neueren Versuch zurück. Es ändert den Ursprungslauf nicht und umgeht keine Freigabe. Das bisherige `project_id` ist nur bei eindeutiger Factory-Zuordnung verwendbar. Die globale YAML-API ohne Factory-ID bleibt als Vorlagenzugang für ältere Clients erhalten; die Oberfläche verwendet immer die ausgewählte Factory.

## Repository und Laufwissen im Factory-Chat

Der Factory-Berater kann über `inspect_factory` selbst im verbundenen Git-Repository recherchieren: Dateinamen filtern, Text suchen, Dateien lesen und den konfigurierten Ausgangsbranch aktualisieren. Jeder Recherche-Schritt nennt den verwendeten Commit. Historische Laufstände werden ausdrücklich über die Lauf-ID ausgewählt und bleiben unverändert. Der Agent kann sämtliche Aufträge und Versuche **der ausgewählten Factory** seitenweise auflisten, eingefrorene Konfigurationen, menschliche Antworten, Stationsresultate, Logs, aufgezeichnete Agentengespräche und Dateiänderungen lesen. Er muss vorhandene Informationen zuerst recherchieren, bevor er den Betreiber nach Pfaden oder Auszügen fragt. Verwendete Quellen erscheinen aufklappbar unter seiner Antwort.

„Repository ansehen“ in der Factory-Konfiguration öffnet denselben Lesezugriff für den Menschen: Suche in Dateinamen oder Inhalten, Textansicht mit Zeilennummern, weitere Seiten sowie Auswahl eines früheren Laufstands. „Quellstand aktualisieren“ holt den konfigurierten Branch in den lokalen Mirror. Ohne Aktualisierung wird der zuletzt gespeicherte Quellstand angezeigt. Dateien aus ungespeicherten lokalen Änderungen werden nicht übernommen.

Diese Recherche hat keine Shell-, Schreib-, Freigabe- oder Jobwerkzeuge. Zugangsdaten-Dateien, private Schlüssel, Binärdateien und Symlink-Ziele werden nicht gelesen; bekannte Zugangs- und Jobschlüssel werden in Ausgaben ausgeblendet. Textdateien sind auf 1 MB begrenzt, Ergebnisse werden seitenweise geliefert. Eine Antwort kann bis zu 40 Leseaufrufe in höchstens 16 Modellrunden verwenden. Lesbare Dateien unter `deployment/` sind verfügbar; die bestehenden Schreibregeln bleiben davon unabhängig. Änderungen an der Factory werden weiterhin als Vorschlag gezeigt und erst mit „Änderungen übernehmen“ gespeichert.

## Bedienung

1. **Factory auswählen → Repository dieser Factory** öffnet einen eigenen Dialog. Das Git-Feld bleibt auch beim Leeren, während Statusabfragen und beim erneuten Öffnen unverändert. „GeldSpur lokal verwenden“ übernimmt den lokalen Vorschlag nur auf Klick. **Repository verbinden:** Git-HTTPS-Adresse oder lokaler Checkout, gewünschter Branch, bei Bedarf Git-Token. Prüfkommandos werden aus `mise.toml`, `package.json` oder pytest-Konfiguration erkannt. Unter den erweiterten Einstellungen lassen sie sich ersetzen und erlaubte Änderungsbereiche festlegen.
2. **Konfiguration → Anbieter verbinden** öffnet einen separaten Dialog. Weitere Zugänge ergänzen die bestehenden; „Als Standard verwenden“ wählt den Standard für neue KI-Prozesse. Unter „In deiner Umgebung“ werden API-Zugänge aus Umgebungsvariablen, nutzbare Codex-Modellkonfigurationen sowie eine lokale Ollama-Instanz erkannt. Die Modellauswahl wird für erkannte Zugänge automatisch geladen. Bei Codex kommt sie aus dem Katalog der vorhandenen Verbindung; vom Anbieter ausgeblendete interne Modelle erscheinen nicht in der Auswahl. Ein zuvor gewähltes Modell bleibt beim erneuten Öffnen ausgewählt. „Verwenden“ prüft das gewählte Modell und übernimmt es erst nach Erfolg; ein fehlgeschlagener Wechsel erhält die bisherige Verbindung. Für OpenAI öffnet **Continue with ChatGPT** die offizielle Browser-Anmeldung ohne API-Schlüssel (siehe unten). Für andere API-Zugänge „API-Schlüssel oder andere Anbieter“ aufklappen, Anbieter auswählen, Schlüssel einfügen, „Modelle laden“ und ein Modell wählen. API-Adresse und Format sind vorbelegt und unter den erweiterten Einstellungen änderbar. „Verbinden & prüfen“ erhält bei Fehlern den bisherigen Zugang. CLI-Installationen ohne nutzbare API-Verbindung werden angezeigt, aber reine ChatGPT-/Claude-Code-Abos werden nicht als API-Schlüssel übernommen.
3. Feature eingeben. Die Spezifikation und das Planreview laufen automatisch. Bei einer offenen Produktentscheidung zeigt **HUMAN benötigt** die konkrete Frage oben auf der Seite. Das Mensch-Symbol markiert die auslösende Station. **Frage beantworten** öffnet Kontext, Verlauf und Antwortfeld; angebotene Antworten füllen nur den Entwurf. Erst **Antwort senden** setzt die Planung fort.
4. An der Station **Freigabe → HUMAN benötigt** oder über **Plan prüfen** den Plan öffnen. **Plan freigeben** und **Überarbeiten** stehen direkt in diesem Dialog. Die Freigabe bleibt an den beim Öffnen gespeicherten Planstand gebunden; ein inzwischen geänderter Plan wird nicht versehentlich freigegeben.
5. Umsetzung, deterministische Prüfungen, Review und begrenzte Nacharbeit verfolgen. Jede Station zeigt ihr Ergebnis, ihren Commit und die Jobausgabe.
6. An der Station **Ergebnisbranch** veröffentlicht **Branch ins Repository übertragen** ausschließlich den eindeutigen `factory/<run-id>`-Branch. Es gibt keinen automatischen Merge oder Deploy. Bei einem lokalen Repository wird nur ein neuer Branch angelegt; dessen Arbeitsverzeichnis bleibt unberührt.

## OpenAI im Browser verbinden

Unter **Konfiguration → Anbieter verbinden → Continue with ChatGPT** bereitet die Factory einen einmaligen Gerätecode vor und versucht, ihn in die Zwischenablage zu kopieren. Nur bei Erfolg erscheint „Zwischenablage kopiert“. Der Code bleibt darunter mit einem Kopier-Icon sichtbar; bei gesperrtem Zwischenablagezugriff kann er manuell kopiert werden. Erst **Weiter zu OpenAI** öffnet die offizielle Anmeldeseite in einem neuen Fenster. Dort den Code einfügen, mit ChatGPT anmelden und bestätigen. Danach erkennt die Factory den Login automatisch. Zur Factory zurückkehren, ein verfügbares Modell auswählen und **Verbinden & prüfen** anklicken. Die Prüfung erzeugt eine kurze Modellantwort und verwendet das Kontingent des verbundenen Plans. Erst nach erfolgreicher Prüfung wird der Anbieter gespeichert. Der bisherige Standardanbieter bleibt erhalten; der neue Zugang kann als Standard oder gezielt pro KI-Prozess gewählt werden.

Die Gerätecode-Anmeldung muss in den ChatGPT-Sicherheitseinstellungen bzw. vom Workspace-Admin aktiviert sein. Der Anmeldelink benötigt keinen Callback zur Factory und funktioniert deshalb auch bei einer Portweiterleitung oder einer geschützten HTTPS-Instanz. Code und **Weiter zu OpenAI** bleiben während der Anmeldung im Dialog verfügbar. Ein Neuladen oder erneutes Öffnen des Dialogs überschreibt die Zwischenablage nicht.

Die Factory benötigt die offizielle Codex-CLI auf ihrem Server (`codex --version`). Das Docker-Image installiert die getestete Version `0.167.0`; bei lokalem Betrieb muss `codex` im Suchpfad des Factory-Prozesses liegen. Anmeldung, Token-Speicherung, Erneuerung, Modellkatalog und Modellaufrufe laufen über `codex app-server` (stdio). Es gibt keine eigene OAuth-Client-Registrierung der Factory mehr und keine Übernahme von Abotokens als API-Schlüssel. Die API-Verbindungen für andere Anbieter bleiben erhalten.

**Zugang bearbeiten** lädt die Modellauswahl; **Erneut mit ChatGPT anmelden** startet einen neuen Login. Jeder Anmeldeversuch verwendet ein eigenes `CODEX_HOME` unter `.local/codex/<id>/` (Verzeichnisse `0700`). Konto-Metadaten liegen unter `.local/oauth/openai/` (Dateien `0600`). Diese Verzeichnisse enthalten private Zugangsdaten und gehören nicht in weitergegebene Archive. Der Browser erhält nur den einmaligen Gerätecode, Status und Kontoinformationen, keine Zugriffstokens. Die Factory liest Tokens ausschließlich für die bestehende Ausgabemaskierung; Codex verwaltet ihre Nutzung. Globale Codex-Konfiguration und OpenAI-API-Umgebungsvariablen werden für diese Verbindung nicht übernommen.

Abbruch, falsches Konto oder fehlgeschlagene Modellprüfung ersetzen keinen gespeicherten Zugang. Beim erneuten Anmelden bleibt der alte Zugang für bereits gespeicherte Laufkonfigurationen erhalten; neue Konfigurationen verwenden nach erfolgreicher Prüfung den neuen Zugang. Bereits über das frühere direkte OAuth-Verfahren verbundene Konten müssen einmal erneut angemeldet werden. Ein offener Versuch wird beim erneuten Öffnen des Dialogs oder Neuladen wieder angezeigt. Nach spätestens 15 Minuten, früherem Ablauf bei OpenAI oder einem Serverneustart muss die Anmeldung neu gestartet werden.

Die Factory übergibt den Gesprächsstand pro Modellanfrage an einen kurzlebigen Codex-Thread. Nur die deklarierten Factory-Werkzeuge werden als dynamische Werkzeuge angeboten; Umgebungszugriff und Shell-Werkzeuge sind deaktiviert. Werkzeuganfragen gehen zurück an den vorhandenen Factory-Ausführungsablauf mit seinen Freigaben. Ergebnisse fließen in den nächsten Gesprächsstand ein. Unerwartete Werkzeug- oder Freigabeanfragen werden abgelehnt.

**Claude:** Die vorhandene Anthropic-Verbindung bleibt eine API-Verbindung. Eine Integration von Claude Code ist nicht Bestandteil dieser Anmeldung.

`tests/test_browser_login.py` prüft HTTP-Ablauf, Prozesskommunikation, Kontotrennung, erneute Anmeldung, Fehler und Modell-/Werkzeugaufrufe mit einer strikten Codex-Prozessfixture. `tests/login-browser.cjs` prüft Code-Anzeige, Pop-up und Fallback, Wiederaufnahme, Modellauswahl und kleine Bildschirmgrößen. Eine vollständige echte Kontoanmeldung erfordert die Bestätigung durch den Nutzer bei OpenAI.

Quellen: [Codex-Anmeldung](https://developers.openai.com/codex/auth/), [Codex App Server einschließlich Gerätecode-Anmeldung](https://developers.openai.com/codex/app-server/).

## Skripte in den Prozesseigenschaften

Bei **Patch & Tests prüfen** stehen die tatsächlichen Prüfkommandos des verbundenen Repositories oben in den Eigenschaften. Jeder Eintrag wird in einer eigenen Shell in `/repo` ausgeführt. Arbeitsverzeichnis, Container-Image und Zeitlimit je Kommando sind sichtbar. Eine vorgeschlagene Änderung der Repository-Zuordnung zeigt die betreffenden Kommandos im Vorher-/Nachher-Vergleich. Ohne konfigurierte Checks wird ausdrücklich angezeigt, dass keine Tests geprüft werden.

**Runner-Skript ansehen** öffnet den aktuell über `FACTORY_RUNNER_SCRIPT` eingebundenen Python-Code (standardmäßig `app/step.py`, im Container `/opt/factory/step.py`). Das ist eine Leseansicht der aktuellen Ausführung, kein historischer Quellcode-Snapshot eines früheren Laufs. Interne Skriptschritte wie Ergebnis, Stopp und Rückmeldung zeigen ihren Zweck und denselben Skriptzugang. Modell und Agentenanweisungen werden nur bei KI-Prozessen angezeigt.

## Plan lesen und inline kommentieren

**Plan öffnen**, **Aufgaben öffnen** und **Szenarien öffnen** zeigen formatiertes Markdown. Eine Textstelle mit der Maus oder Tastatur markieren: Das Kommentarfeld öffnet sich direkt an der Textstelle und erhält automatisch den Fokus. **Enter** speichert die Anmerkung, **Shift+Enter** fügt eine neue Zeile ein; **Anmerkung speichern** bleibt als Schaltfläche verfügbar. Bereits gespeicherte Anmerkungen lassen sich über die Markierung oder die Kommentarliste bearbeiten und löschen. Kommentare aus den drei Dokumenten werden gemeinsam gesammelt. Sie bleiben als Entwurf in dieser Browsersitzung erhalten, auch nach erneutem Öffnen; sie werden noch nicht an die Factory übertragen. Ein geänderter Dokumentstand übernimmt keine Markierungen aus dem alten Text.

Bei einer offenen menschlichen Planfreigabe sendet **Zur Überarbeitung senden** die gesammelten Textstellen, Dateipfade und Kommentare über die bestehende Review-Aktion zurück an die Planung. Das ist keine Implementierungsfreigabe. Der Server prüft weiterhin den gespeicherten Plan-Digest; bei Ablehnung bleiben die Kommentare erhalten. Die reine Prozessansicht erlaubt Entwürfe, aber keinen Versand an die Pipeline.

Die lokal eingebundene Bibliothek [Recogito Text Annotator](https://github.com/recogito/text-annotator) übernimmt Textauswahl und Markierungen, `marked` das Markdown und `DOMPurify` dessen Bereinigung. Es wird kein externer Dienst verwendet. Plannotators UI ist an dessen React-/Workspace-Pakete gebunden; hier bleibt die bestehende Oberfläche erhalten. Abhängigkeiten und Lizenzen liegen unter `static/vendor/reader/`. Nur zum Neubauen der Bibliotheken: `npm ci --ignore-scripts && npm run build:reader`; der normale Start verwendet die mitgelieferten Dateien.

## Rückfragen, Prozessverlauf und Bearbeitung

Liste und Fabrik verwenden dieselben Statusangaben: Grün = arbeitet, Orange = Mensch benötigt, Rot = Befund/Fehler/Stopp, gedecktes Grün = erledigt. Jede Station trägt zusätzlich einen lesbaren Status. Ein Befund allein ist keine Aufforderung an den Menschen: Während automatischer Nacharbeit steht ausdrücklich „keine Antwort nötig“. Bei einem gestoppten Lauf zeigt die Auftragsübersicht Stoppgrund, letzten noch offenen Befund und die nötige Vorbereitung eines neuen Versuchs. Prozessmenü und Prozessansicht zeigen dagegen den eigenen Status und Befund der ausgewählten Station beziehungsweise des ausgewählten Besuchs. Eine noch nicht erreichte Freigabe heißt „Noch nicht besucht“; sie übernimmt keine Fehlermeldung aus dem Planreview. Ein gestoppter Lauf wartet auf keine Chatantwort; die Anzeige ändert weder Schreibrechte noch den Laufzustand.

Ein Klick auf eine Station öffnet ihre Aktionen:

- **HUMAN benötigt** steht zuerst, wenn eine Antwort oder Planfreigabe aussteht. Rückfragen zeigen den tatsächlichen Wortlaut, Kontext, vorhandene Antwortmöglichkeiten und Verweise auf Plan, Aufgaben und Szenarien. Die sichtbaren Agentennachrichten und Werkzeugaufrufe stehen darunter. Antworten werden dem jeweiligen Besuch zugeordnet; eine inzwischen überholte Frage kann nicht versehentlich beantwortet werden.
- **Prozess anschauen** öffnet denselben Verlauf nur lesend, ohne Antwort- oder Freigabefeld. Hier sind Besuchsauswahl, Ergebnis und Commitstände sowie Dateien, Gesamtdiff und Jobausgabe erreichbar. Das Prozessmenü bietet bei einem aktiven Lauf außerdem **Lauf stoppen**; an der abgeschlossenen Ergebnisstation steht die Branch-Übertragung bereit. Ab dieser Version werden sichtbare Agentennachrichten und Werkzeugaufrufe lokal aufgezeichnet. Ältere Besuche zeigen ihre gespeicherten Ergebnisse und Jobausgaben mit einem entsprechenden Hinweis; ein fehlender Chat wird nicht nachträglich erfunden.
- **Mit Agent nachsteuern**, im Prozessmenü und direkt in der Prozessansicht, öffnet den Factory-Berater mit Auftrag, letzten Ergebnissen, Plan und geltenden Schreibregeln. Er nutzt den verbundenen Modellanbieter und erstellt geprüfte YAML-Vorschläge. Erklärung, Änderungsdiff und zusätzliche Schreibpfade sind vor dem Übernehmen sichtbar. Der Berater führt keine Shellbefehle aus und implementiert kein Feature.
- **Änderungen im Chat:** Der ausgewählte Prozess bleibt als Kontext erhalten. Bearbeitbar sind Name, Stationsbezeichnungen, zusätzliche `instructions` für KI-Stationen und Ausführungslimits sowie `project_access` für eng begrenzte Schreibpfade pro Projekt. Die zehn Stationen, Jobtypen und Übergänge bleiben im PoC fest. Ungültige Änderungen werden mit einer Erklärung abgelehnt; der Entwurf bleibt erhalten. Änderungen gelten ausschließlich für neue Läufe. Bestehende Läufe verwenden weiterhin ihre gespeicherte Konfiguration.

Notwendige Produktfragen können schon bei der Spezifikation entstehen; die Factory erfindet keine Entscheidung, um erst beim Planreview nachzufragen. Die Oberfläche ordnet die Frage ihrer tatsächlichen Station zu, auch wenn intern der Rückmeldeschritt läuft. Rückfragen verbrauchen künftig keine Planüberarbeitungsrunde. Die Planfreigabe bleibt eine separate Entscheidung vor der Umsetzung.

Für alte Rückfragen ohne eigenes Kontextfeld zeigt die Oberfläche nach Möglichkeit den passenden Abschnitt aus dem damals gespeicherten Plan. Neue Agentenausgaben sollen Frage, Begründung und kurze Antwortmöglichkeiten getrennt liefern. Antwortentwürfe bleiben während der laufenden Statusaktualisierung sowie beim Schließen und erneuten Öffnen des Chats erhalten (bis zum Neuladen der Seite).

Die sichtbaren Sitzungsverläufe liegen unter `.local/jobs/<step-id>/session.json`, außerhalb des Repositorys. Systemanweisungen und privates Modell-Reasoning werden nicht aufgezeichnet; bekannte Factory-, Job-, Modell- und Git-Zugangsschlüssel werden ausgeblendet. Werkzeugausgaben können weiterhin Quellcode und Projektdaten enthalten und gehören wie die übrigen lokalen Laufdaten nicht in öffentliche Archive.

Der Berater speichert den Dialog und den letzten Vorschlag unter `.local/coaching/`. Beim erneuten Öffnen wird die letzte Beratung für Lauf und Station geladen. **Änderungen übernehmen** speichert die geprüfte Konfiguration und gegebenenfalls Factory-Name/Repository-Zuordnung gemeinsam. Veraltete Vorschläge werden auch bei zwischenzeitlich geänderten Factory-Metadaten abgelehnt. Die lesbare Vorschau wird aus den tatsächlichen Konfigurationsunterschieden berechnet. Planungsdokumente bestehender Aufträge sind Kontext und werden nicht vom Konfigurationsberater überschrieben. Ein veralteter Vorschlag wird abgelehnt, wenn jemand die Factory inzwischen geändert hat. **Mit dieser Factory neu planen** startet separat einen neuen Lauf mit dem bisherigen Auftrag und den geklärten Nutzerantworten; der neue Lauf benötigt erneut die Planfreigabe. Der Ausgangslauf wird nicht verändert. Wiederholte Klicks erzeugen keinen zweiten neuen Versuch.

Zusätzliche Schreibfreigaben sind projektbezogen:

```yaml
project_access:
  "<Projekt-ID aus der Factory>":
    write_paths:
      - deployment/keycloak-theme/geldspur/**
```

Das Beispiel muss die tatsächliche Projekt-ID enthalten. Freigaben gelten zusätzlich zu den bisherigen Projektpfaden und werden mit jedem neuen Lauf gespeichert. Für `deployment/` sind nur konkrete Dateien oder Unterbäume ab drei Pfadbestandteilen erlaubt; `deployment/**`, Pfadtraversierung und Änderungen an `.git`, `.github` oder `.factory` sind ausgeschlossen. Die Regel wird sowohl dem Agenten mitgegeben als auch bei der Dateiübernahme durchgesetzt. Andere Projekte und bestehende Läufe erhalten die Freigabe nicht. Repository-Regeln gelten weiterhin; Schreibrechte erlauben weder Deploy noch Zugriff auf Zugangsdaten. Die frühere pauschale `deployment/`-Sperre bleibt ohne ausdrückliche Ausnahme wirksam.

Authentifizierte Endpunkte: `GET /api/steps/{step_id}/session`, `GET /api/factory/config` und `POST /api/factory/config` mit `content` und `revision`. Chatmodelle: `GET /api/factory/coach-models` liefert den Katalog, das Standardmodell und eine undurchsichtige Kennung des verbundenen Zugangs. Beratung: `POST /api/factory/coach` mit `message`, optional `model`, `provider_id`, `session_id` und entweder `factory_id` für die gesamte Factory oder `run_id` und `stage` für einen Prozess. Ein optionaler `run_id` liefert beim Factory-Chat zusätzlichen Auftragskontext; seine Factory-Zugehörigkeit wird geprüft. `GET /api/factory/coach?factory_id=…` lädt das letzte Factory-Gespräch; `GET /api/factory/coach?run_id=…&stage=…` lädt den letzten Dialog. Übernahme: `POST /api/factory/coach/{session_id}/apply` mit `proposal_id`; neuer Versuch: `POST /api/factory/coach/{session_id}/retry`. Veraltete Konfigurationsstände werden mit HTTP 409 abgelehnt. Antworten verwenden `POST /api/runs/{run_id}/decision` mit `action: reply`, `feedback` und der angezeigten `question_id`.

## Prozesse

`factory.yaml` enthält genau die zehn Stationen der Grafik:

- Feature spezifizieren → Planreview → Freigabe → Umsetzen → Patch & Tests prüfen → Review → Ergebnisbranch.
- Planbefunde führen zurück zur Spezifikation; menschliche Änderungswünsche ebenfalls.
- Prüf- oder Reviewbefunde führen über Nacharbeit zurück zur Umsetzung, höchstens dreimal.
- Ablehnung, Fehler oder manueller Stopp führen zu Stopp im Thread und Rückmeldung im Thread.
- Rückfragen warten auf eine Antwort. Menschliche Wartezeiten belegen weder einen Job-Container noch einen Windmill-Worker.

Windmill übernimmt **Jobqueue, Worker, Jobprotokolle und Jobstatus**. Die kleine Factory-API übernimmt die YAML-Übergänge, Planfreigaben, Git-Übergaben und Oberfläche. Diese Version importiert die Factory noch nicht als nativen Windmill Flow. Das ist eine bewusste MVP-Grenze, keine nachgebaute Windmill-Oberfläche.

Jede automatische Station startet einen eigenen Docker-Container mit einem frischen Checkout des Eingangscommits. Der Container erhält weder den Docker-Socket noch den API-Schlüssel. Modellaufrufe laufen über eine auf diesen Job begrenzte Verbindung zur API. `.git` ist im Job schreibgeschützt. Erst der kontrollierte Übergabeschritt schreibt den Commit.

OpenSpec-Dokumente liegen unter `openspec/changes/factory-<id>`, Stationsausgaben unter `.factory/<id>/<job-id>/result.json`. Der Ergebnisjob erzeugt zusätzlich `result.patch`. Containerlogs liegen lokal außerhalb von Git. Vor der Übertragung sind Commits im privaten Factory-Mirror und in der Oberfläche sichtbar. Git-Zugangsdaten werden ausschließlich für Clone/Fetch/Push verwendet.

## Ressourcen direkt in der Factory steuern

**Factory-Eigenschaften** zeigt gemeinsame RAM- und temporäre Speicherlimits; jede KI- oder Skriptstation zeigt zusätzlich ihre effektiven Werte und die Herkunft. Über **Im Chat weiter bearbeiten** zum Beispiel schreiben: „Für die Factory 4 GiB RAM und 2 GiB temporären Speicher; für Patch & Tests prüfen 6 GiB RAM und 3 GiB temporären Speicher.“ Der Agent erstellt einen geprüften Vorschlag. Gemeinsame Änderungen färben die Factory grün, Prozessvorgaben die entsprechende Station. Erst **Änderungen übernehmen** speichert.

Über das Zahnrad an einem Speicherwert lassen sich RAM und temporärer Speicher auch direkt bearbeiten. „Dieser Prozess“ setzt eigene Werte nur für die gewählte Station; „Gemeinsame Factory-Vorgabe“ ändert den Standard dieser Factory. Im Dialog können eigene Vorgaben wieder auf Vererbung zurückgesetzt werden. Erst **Werte speichern** übernimmt die Änderung. Ein ⓘ direkt hinter jedem Speicherwert zeigt dessen Herkunft beim Darüberfahren oder Antippen. Bei einem offenen Chatvorschlag bleibt die Bearbeitung im Chat; zwischenzeitliche Konfigurationsänderungen werden beim Speichern erkannt.

Die optionale Konfiguration in `factory.yaml` lautet:

```yaml
resources:
  memory_mb: 4096
  tmp_mb: 2048
stations:
  verify:
    # Bestehende Bezeichnung, Art und Übergänge bleiben erhalten.
    resources:
      memory_mb: 6144
      tmp_mb: 3072
```

Das Beispiel zeigt nur die zusätzlichen Felder. Beide Werte sind ganze MiB und müssen gemeinsam gesetzt werden. Reihenfolge: **Prozess → Factory → Instanz**. Ohne eigene `resources` erbt der Prozess die Factory-Vorgabe. Bei Menschenstationen sind diese Felder nicht erlaubt.

Beim Start eines Versuchs werden die effektiven Ressourcen je Station gespeichert. Spätere Änderungen an Factory oder Instanz verändern diesen Versuch nicht; neue Aufträge und manuelle Wiederholungen verwenden die aktuelle Konfiguration. Die tatsächlich verwendeten Werte stehen außerdem in den Besuchsdetails. Ältere Versuche ohne Ressourcensnapshot verwenden weiterhin die frühere Auflösung beim Containerstart.

**Temporäre Dateien zählen zum RAM-Limit**; die 2 GiB werden nicht zusätzlich zu den 4 GiB reserviert. Mehrere gleichzeitig aktive Jobs teilen sich den verfügbaren Host-RAM. Diese Einstellungen vergrößern keine Docker-Festplatte und installieren keine fehlenden Werkzeuge oder Dienste.

Die gemeinsame Instanzvorgabe bleibt optional als Rückfallwert konfigurierbar:

```sh
.venv/bin/python scripts/configure-runner.py --memory-mb 4096 --tmp-mb 2048
```

Ohne Argumente zeigt das Programm den Rückfallwert. Instanzen ohne gespeicherte Vorgabe verwenden 1 GiB / 256 MiB. Eine konfigurierte Factory- oder Prozessvorgabe hat immer Vorrang.

## Laufzeit und Grenzen

- **Ein vertrauenswürdiger Betreiber**, ein API-Prozess. Der Zugangslink erlaubt Repository-, Modell- und Jobverwaltung. Kein Mehrmandantenbetrieb, keine Nutzerrollen und kein öffentliches Hosting ohne TLS und zusätzliche Zugangsabsicherung.
- Zugangsschlüssel und Anbieterzugänge liegen in `.local/`, mit eingeschränkten Dateirechten. Die Datenbank ist nicht zusätzlich verschlüsselt. Dieses Verzeichnis niemals veröffentlichen.
- OpenAI Responses, OpenAI-kompatible Chat Completions und Anthropic Messages sind gegen einen lokalen externen Testanbieter Ende zu Ende geprüft. Die vorhandene Codex-Modellverbindung wurde zusätzlich mit einer echten Antwort und einem Tool-Aufruf samt Rückgabe geprüft. Dabei wurde weder ein GeldSpur-Lauf gestartet noch ein Anbieter automatisch als aktiver Zugang gespeichert. Erkennung findet ausschließlich in der Serverumgebung statt; ein Compose-Container sieht Host-Konfigurationen nur, wenn der Betreiber sie ausdrücklich verfügbar macht.
- Das Standard-Runner-Image enthält Python, Git, curl, uv und mise. Die lokale Instanz bindet uv und mise schreibgeschützt vom Host ein. Projektabhängigkeiten und Node-Versionen können innerhalb des Jobs installiert werden. Eine Anwendung mit Datenbanken, Browser-Bibliotheken oder zusätzlichen Diensten braucht eine passende Testumgebung bzw. ein eigenes Runner-Image. Insbesondere GeldSpurs vollständige Backend-/Browser-Suite wurde hier nicht ausgeführt.
- Slack-Zugänge lassen sich mit `auth.test` prüfen und speichern. Automatische Slack-Nachrichten, Rückfragen über Slack und externe CI-Pipelines sind noch nicht implementiert. Rückmeldungen erscheinen im eingebauten Factory-Thread. Es werden keine Nachrichten an Dritte gesendet.
- VPS/Docker ist der erste Betriebsweg. Ein Kubernetes-Job-Executor ist noch nicht implementiert.
- Freigaben und Queuezustand überleben einen API-Neustart. Ein unterbrochener aktiver Job wird bei einem Transportfehler kontrolliert gestoppt; es gibt noch keine automatische Wiederholung beliebiger externer Seiteneffekte.

## Start auf einem normalen Docker-Host

```sh
python3 scripts/start-compose.py
```

Das baut Runner und API, startet Postgres und Windmill und bindet die Oberfläche an `127.0.0.1:8787`. Der Zugangsschlüssel liegt danach unter `.local/compose/ui-token`. Für Git-HTTPS-Repositories sind keine weiteren Host-Mounts nötig. Lokale Checkouts müssten ausdrücklich in den API-Container eingebunden werden.

Die Compose-Konfiguration ist syntaktisch geprüft, aber in dieser speziellen Umgebung nicht vollständig gestartet: Docker-Speicher ist knapp und der ARM-Kernel verwendet 16-KiB-Seiten, mit denen das veröffentlichte Windmill-Binary nicht direkt startet. Die laufende lokale Instanz verwendet deshalb Windmill **1.600.0**, Postgres **18.6**, einen separaten Worker und QEMU 7 für das originale x86-Binary. Die normalen Compose-Images benötigen diesen lokalen Workaround nicht auf einem üblichen 4-KiB-Linux-Host. Vor einem öffentlichen Serverbetrieb eine aktuelle unterstützte Windmill-Version separat prüfen.

Lokale Dienste neu starten:

```sh
.venv/bin/python scripts/start-local-runtime.py
.venv/bin/python scripts/connect-windmill.py
.venv/bin/python scripts/serve-local.py
```

Stoppen: `python3 scripts/stop-local.py`. Das stoppt nur die in dieser Instanz aufgezeichneten Dienste und Job-Container; Dateien und Datenbanken bleiben erhalten. Compose: `docker compose --env-file .local/compose.env stop`.

## Prüfen

```sh
uv venv .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/ruff check app tests scripts
.venv/bin/ruff format --check app tests scripts
node --check static/app.js
node --check static/run-status.js
npm install
npx playwright install chromium
.venv/bin/python -m pytest tests -q
.venv/bin/python scripts/test-browser.py
node tests/status-browser.cjs
node tests/home-browser.cjs
node tests/reader-browser.cjs
node tests/chat-browser.cjs
node tests/chat-history-browser.cjs
node tests/designer-browser.cjs
```

Integrationstests benötigen den lokalen Windmill-Server, den Worker und das Runner-Image. Nur die externe Modellschnittstelle wird ersetzt; HTTP, Jobqueue, Container, Prüfkommandos, Freigaben, Artefakte und Git-Branches sind echt. Browserprüfungen benötigen Playwright (`PLAYWRIGHT_MODULE`) und Chromium (`CHROMIUM_PATH`). `tests/status-browser.cjs` prüft zusätzlich mit kontrollierten API-Antworten die Statusübergänge, identische Farben in Halle und Liste, Prozessdialoge und Handyansichten, ohne Jobs zu starten oder API-Schreibzugriffe zu erlauben. `tests/designer-browser.cjs` prüft grüne Vorschläge, Eigenschaftenvergleiche, Tastaturbedienung und die Abgrenzung veralteter/ungültiger Vorschläge mit kontrollierten Antworten ohne Schreibzugriffe. Testläufe arbeiten in eigenen Repositories und Datenverzeichnissen; sie tauchen nicht in der Benutzer-Factory auf.

## Oberfläche und Modellverbindungen

Die Wortmarke, BrandMark-Grafik, Typografie-Hierarchie und Farben stammen aus der aktuellen Deploy-Your-Startup-Webseite (`#18191b`, `#e7e7e4`, `#9cbedc`). Die originale Fabrikgrafik bleibt erhalten. Repository und Modellanbieter haben unabhängige Formulare mit erhaltenen Eingabeentwürfen.

Codex-Konfiguration wird aus `CODEX_HOME` oder `~/.codex` gelesen. Übernommen werden nur konfigurierte Modell-API-Zugänge (Provider-Bearer oder API-Schlüssel); OAuth-Abodaten werden nicht als allgemeine API-Schlüssel umgedeutet. Schlüssel verlassen die serverseitige Verbindung nicht in Richtung Browser oder Job-Container.

Quellen: [Codex models](https://developers.openai.com/codex/models/), [Codex authentication](https://developers.openai.com/codex/auth/), [Codex configuration reference](https://developers.openai.com/codex/config-reference/), [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling).
