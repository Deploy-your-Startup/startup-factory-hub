# Factory Hub für Windmill

Der **Factory Hub** zeigt alle Fabriken auf einem zoombaren Board. Eine
**Fabrik** bündelt die verfügbaren **Produktionslinien** und die Läufe eines
Projekts. Windmill steuert Planung, Rückfragen, Freigabe, Umsetzung, Prüfungen,
Nacharbeit und Abschluss.

[Projektpakete interaktiv und in der Fabrik](docs/project-harness.md) ·
[Begriffe und Navigation · ADR 0002](docs/adr/0002-factory-hub.md) ·
[Auslieferung pro Startup · ADR 0003](docs/adr/0003-startup-delivery.md) ·
[Engine und Open Factory Spec · ADR 0004](docs/adr/0004-factory-engine.md) ·
[Portfolio importieren und Produktionslinien öffnen](docs/portfolio-pilot.md) ·
[KI wählt Bilder für einen PR](docs/visual-scenes.md)

## Eine Suchfunktion durch die Fabrik schicken

Was passiert, wenn alle Tests grün sind und die Suche bei null Treffern
trotzdem keine Erklärung anzeigt? Probiere es mit synthetischen Projekten
und lokalen Modellantworten aus.

| Frage | Einstieg | Woran du es erkennst |
| --- | --- | --- |
| Welchen Test haben wir vergessen? | [Suchrundgang mit Windmill](demos/engine-search/README.md) → Anforderungsnachweise | Für `SEARCH-MATCH` gibt es einen JUnit-Beleg. `SEARCH-EMPTY` bleibt offen. |
| Was passiert mit einer Pflichtprüfung für den Leerzustand? | [Zusätzliche Prüfungen im Designer](docs/station-contracts.md#zusätzliche-prüfungen-im-designer-vorführen) | Nach dem Fehler führt die Linie zurück zur Umsetzung. Die nächste Prüfung gilt für den korrigierten Commit. |
| Hilft eine strengere Review-Anweisung? | [Review-Varianten vergleichen](docs/review-comparison.md) | Einmal verbessert sich das Verhalten. Im Gegenbeispiel steigt nur der Score. |
| Hilft der Suchhinweis echten Nutzern? | [Produktexperiment](docs/product-experiment.md) | Mit Beispielzahlen übst du die Entscheidung bei zu wenigen Daten und bei erreichtem Ziel. Für eine Produktaussage brauchst du eigene Beobachtungen. |

## Ziel für den selbst gehosteten Factory Hub

Jeder Owner betreibt eine eigene Instanz. Für den Umbau gilt das [Produktkonzept der AI Factory](https://deploy-your-startup.com/ai-factory/). Die Standardlinie startet mit acht Stationen und lässt sich um Projektprüfungen erweitern. Eine Fabrik kann ihren Build aufteilen, den Planreview weglassen und einen oder zwei Code-Reviews durchlaufen. Die folgenden Punkte beschreiben das längerfristige Ziel.

- **Eine editierbare Linie.** Eine versionierte Definition bestimmt Stationen, Übergänge, Modelle, Skills, Runden und Budget. Designer und Coach zeigen Änderungen als Vorschlag. Nach der Übernahme müssen die gezeichnete und die von Windmill ausgeführte Linie übereinstimmen. Jeder Lauf behält seinen Stand.
- **Eine Schnittstelle pro Startup.** Die Linie fragt Aktionen und Dokumente mit Namen an. Das Startup liefert über seine `factory-interface.yaml` die passenden Kommandos, Testreports und Reviewregeln aus einem festen Commit. Fehlt ein benötigter Eintrag, meldet die Fabrik das vor dem ersten Modellaufruf.
- **Ein nachvollziehbarer Lauf.** Der Owner gibt Brief und Szenarien vor dem Build frei. Die Prüfung läuft isoliert auf einer frischen Kopie. Zu jedem Szenario gehört ein bestandener Test. Befunde gehen mit ihrem Nachweis in eine begrenzte Nacharbeit. Ein unabhängiges Review geht der Übergabe des geprüften Patches voraus. Der Owner entscheidet über PR und Merge.

Die Fabrik soll für jeden Stationsbesuch Eingaben, tatsächliche Schritte, Ausgaben und die nächste Übergabe zeigen. Festgehaltene Einstellungen, Runden, Zeit und gemessene Nutzung machen Versuche vergleichbar. Fehlende Messwerte erscheinen als unbekannt.

## Vom Wunsch zum Auftrag

Eine grobe Idee genügt. Die Standardlinie beginnt mit einem gemeinsamen Brief.
Die KI liest das Projekt und fragt bei offenen Entscheidungen einzeln nach.
Ergänze die Zusammenfassung im Gespräch oder wähle **Spezifikation erstellen**.
Erst nach dem Entwurf und dem optionalen Planreview entscheidest du über den Build.

In `workflows.feature.stations.specify` der Projektdatei `factory.yaml` legt
`crew: pair` die Zusammenarbeit fest. `refinement` beschreibt die Gesprächsführung,
`draft_action` benennt den Schritt zum Entwurf. Ein leerer Text überspringt diese
Bestätigung. Mit `crew: ai` startet die Spezifikation direkt. Ergänze fachliche
Vorgaben unter `instructions` und verweise mit `inputs` auf Projektressourcen.

Nacharbeit übergibt Checkausgaben und Reviewbefunde automatisch an die Umsetzung.
Unter `rework.inputs` benannte Unterlagen erhalten die Builder ab der ersten Reparatur.
`limits.rework` begrenzt die Wiederholungen. Das Übergangsziel `stop` beendet den Lauf an der aktuellen Station.
Die Rakete bleibt dort stehen und der Lauf zeigt den Grund. Die Rückmeldung bleibt im Verlauf. Ältere Läufe behalten ihren Stand.

## Ein Startup verbinden

[Stationen und Projektfunktionen](docs/station-contracts.md) erklärt die
beiden YAML-Dateien. Neue Aufträge benötigen eine versionierte
`factory.yaml` und `factory-interface.yaml` im jeweiligen Startup-Repository.
Sie bestimmen dessen Prozess, Aktionen und Nachweise.

## Frische Installation aus GitHub

Voraussetzungen: Git, Python 3 und Docker mit BuildKit und Compose ab 2.17 (gemeinsame Build-Kontexte).

```sh
git clone https://github.com/Deploy-your-Startup/startup-factory.git
cd startup-factory
python3 scripts/start-compose.py
```

Beim ersten Start kompiliert Docker Windmill v1.910.0 aus dem in [Windmill.Dockerfile](Windmill.Dockerfile) festgelegten und per Git-Prüfsumme verifizierten Quellstand. Der erste Build kann länger dauern und benötigt Platz für die Rust-Abhängigkeiten. Server und beide Worker verwenden dasselbe Build-Ergebnis. Sobald das öffentliche Paket für beide Architekturen vorliegt, kann `WINDMILL_DIST` in [compose.yaml](compose.yaml) auf dessen unveränderlichen GHCR-Digest gesetzt werden.

Vor dem Upgrade einer bestehenden Installation laufende Aufträge abschließen, PostgreSQL und das lokale Factory-Datenverzeichnis sichern und die Wiederherstellung testen. Der Server migriert die Datenbank beim Start. Für eine Rückkehr zur vorherigen Version den dazugehörigen Datenstand wiederherstellen.

Wir bauen ohne Enterprise-Funktionen. Die Binary steht unter der AGPLv3. Die [Quellen und Bauanleitung](WINDMILL-SOURCE.md) sind frei zugänglich. Lizenztexte und Hinweise liegen unter `/usr/share/doc/windmill/`.

Die zum Windmill-Paket gehörenden Build-Dateien [Windmill.Dockerfile](Windmill.Dockerfile), [windmill-notices.py](scripts/windmill-notices.py), [windmill.yml](.github/workflows/windmill.yml) und [WINDMILL-SOURCE.md](WINDMILL-SOURCE.md) dürfen unter der [GNU AGPL Version 3](https://github.com/windmill-labs/windmill/blob/b809c0bffb5356d8b3554f96725aa12c6f855c25/LICENSE-AGPL) verwendet, geändert und weitergegeben werden. Das gilt auch für die Fassungen dieser Dateien in den zugehörigen Paketversionen. Diese Freigabe beschränkt sich auf die genannten Dateien.

Danach `http://localhost:8787/` öffnen und den Schlüssel aus `.local/compose/native-ui-token` verwenden. Der Start erstellt Windmill, dauerhafte Worker und den Factory Hub und installiert die Skripte und den Workflow. Repository-Verbindungen, Konten und Aufträge richtest du anschließend in der Oberfläche ein.

Die lesbare native Flow-Definition liegt unter [`windmill/order.flow.json`](windmill/order.flow.json). Sie wird aus [`windmill_factory/flow.py`](windmill_factory/flow.py) erzeugt und enthält keine lokalen Skripthashes oder Zugangsdaten. Die referenzierten Skripte werden durch den Installer bereitgestellt. Nach Ablaufänderungen `python3 scripts/export-windmill-flow.py` ausführen; `--check` prüft, ob der Export aktuell ist.

## Lokal öffnen

Die bereits umgestellte Instanz läuft auf **Port 8787**:

```sh
python3 scripts/open-local.py
```

Das öffnet einen persönlichen Zugangslink. Alternativ den Inhalt von `.local/native-ui-token` in das Anmeldefeld einfügen. Der frühere Zugangsschlüssel gilt nicht für die neue Windmill-Anbindung. Der neue Schlüssel darf die Skripte des Factory Hubs ausführen und Jobzustände lesen. Er ist kein unbeschränkter Windmill-Administratorschlüssel. Die Oberfläche speichert ihn nur in der Browsersitzung.

Neustart der vorhandenen lokalen Installation:

```sh
.venv/bin/python scripts/start-local-runtime.py
.venv/bin/python scripts/serve-local.py --restart
```

Windmill läuft auf Port 8800, seine internen Worker-Endpunkte auf 8801/8802. Diese Installation verwendet auf dem ARM-Host mit 16-KiB-Seiten den bereits eingerichteten QEMU-Startpfad. `start-local-runtime.py` setzt diese vorhandenen Binärdateien voraus. Eine neue Installation nutzt den Compose-Weg unten.

## Architektur

```mermaid
flowchart LR
    Browser[Factory Hub] --> Web[Statische Dateien und API-Proxy :8787]
    Web --> WM[Windmill-API und Flow-Engine]
    WM <--> DB[(Windmill PostgreSQL)]
    WM --> Control[Worker für Bedienaktionen]
    WM --> Work[Dauerhafte Worker für Projektarbeit]
    Control <--> Data[(Git-Spiegel, Checkouts, Sitzungen und Codex-Konten)]
    Work <--> Data
    Work --> Model[Modellanbieter oder Codex CLI]
    Work --> Git[Git-Repository]
```

- **Oberfläche:** `static/windmill-api.js` ordnet Bedienaktionen einzelnen Windmill-Skripten zu, startet Jobs und liest deren Ergebnis. `scripts/serve-ui.mjs` liefert Dateien aus und leitet `/api/` unverändert weiter. Dort liegt keine Geschäftslogik.
- **Ablauf** – `windmill_factory/line.py` prüft die aufgelöste Linie und ihre erlaubten Übergänge. `windmill_factory/flow.py` erzeugt pro Versuch einen Windmill-Flow mit festgehaltenen Skriptversionen. Die Engine prüft das Ergebnis und bestimmt die nächste Station im gespeicherten Graphen. Windmill führt die zugehörigen Jobs aus und wartet bei menschlichen Entscheidungen. Bestehende Versuche ohne Graph behalten ihren bisherigen Ablauf.
- **Fachdaten:** Fabriken, Projekte, Läufe und Stationsbesuche sind Windmill-Ressourcen. Zugangsdaten darin verweisen auf verschlüsselte Windmill-Secret-Variablen. Die Laufdaten bilden den sichtbaren Zustand ab. Windmill kontrolliert die Ausführung und den Abbruch.
- **Projektarbeit:** Jeder Prozessbesuch erhält einen eigenen Git-Checkout. Der Worker führt Befehle direkt aus. Es gibt keinen zusätzlichen Container pro Job und keinen Docker-Socket im Worker. Git-Artefakte, Beratungen und private Codex-Konten liegen auf einem gemeinsamen dauerhaften Datenträger.
- **Versionen:** Die Installation legt unveränderliche Kopien des Fachcodes unter `.local/releases/<hash>` an. Windmill-Skripthashes verweisen auf diese Kopien. Neue Installationen verändern bereits gestartete Abläufe nicht.

Der gemeinsame Worker ist die gewählte Vertrauensgrenze. Einzelne Jobs haben getrennte Checkouts und bereinigte Umgebungsvariablen, aber keine eigene Betriebssystem-Isolation. Das ist für vertrauenswürdige Projekte gedacht; ein Shellprozess hat die Rechte seines Workers. Die Pfadprüfung schützt die übernommenen Git-Änderungen und ist keine Betriebssystem-Sicherheitsgrenze.

## Bedienung

### Wenn eine Station unterbrochen wird

Öffne den Laufstatus oder **Prozess & Grund ansehen**. Bei einem technischen
Stopp zeigen beide die betroffene Station, einen eingegrenzten Fehlergrund und
den nächsten Schritt. Freie Fehlermeldungen aus Befehlen und Anbieterantworten
werden dafür nicht übernommen. Prüfe bei einem Verbindungsabbruch zuerst, ob
in Windmill noch ein Job arbeitet. **Erneut versuchen** erzeugt einen neuen
Versuch, sofern es noch keinen Nachfolger gibt.

Wenn Windmill denselben Job erneut zustellt, bleibt es bei einem Stationsbesuch.
Vor dem internen Push speichert der Hub den geprüften Commit und das Ergebnis
in der Windmill-Ressource des Besuchs. Nach einem Abbruch gleicht er diesen
Stand mit dem Git-Spiegel ab. Weicht der Branch ab, stoppt die Übernahme.
Ohne gespeichertes Ergebnis legt der Hub den abgebrochenen Checkout beiseite
und beginnt am gespeicherten Eingangscommit. Dabei können Modellaufrufe und
Projektbefehle erneut ausgeführt werden. Der bisherige Verbrauch bleibt erhalten.
Es gibt keine zusätzliche automatische Wiederholung durch den Hub.

### Vom Factory Hub zum Lauf

Suche über **Fabrik finden** oder öffne die **Liste**. Bei mehreren Läufen
führt der Klick auf eine Fabrik zuerst in ihre Übersicht. Dort siehst du die
Produktionslinien und die offenen Aufträge. **Du bist dran** zeigt Rückfragen
und Freigaben, **In Arbeit** die aktiven und wartenden Jobs. Unter **Verlauf**
findest du Ergebnisse, gestoppte Läufe und frühere Versuche. Bei einem
einzelnen aktuellen Lauf öffnest du ihn direkt. Sind zwei Linien verfügbar
und gibt es noch keinen Lauf, kannst du in der Übersicht die Linie wählen.

Über **Zur Fabrik** kommst du aus dem Auftrag oder dem Designer zur Übersicht.
**Standardlinie** öffnet den Designer, **Neuer Auftrag** das zugehörige Formular.
Bei verbundenen Startups führt **Ideenentwicklung** zur gemeinsamen
Ideenlinie mit festem Projektfokus. Unter **Auftrag prüfen** bleibt die
Planprüfung am lokalen Git-Stand verfügbar. In der zentralen Ideenwerkstatt
wählst du zwischen neuen Startups und einem bestehenden Projekt.
Die [Anleitung zum Portfolio](docs/portfolio-pilot.md) beschreibt die Zuordnung.

### Produktionslinien planen

Öffne **Zeitpläne → Zeitplan erstellen** im Designer, in der Ideenentwicklung
oder in der Auftragsprüfung. Pro Plan wählst du Wochentage, Ortszeit, Zeitzone,
Auftrag bzw. Recherchewunsch, Modellanbieter, Modell und optionale Grenzen
für Tokens und API-Gegenwert in Euro pro Lauf. Mehrere Pläne erlauben
verschiedene Zeiten und Aufträge. Neue Pläne sind zunächst pausiert.
**Aktivieren** zeigt den nächsten Start an. Änderungen und Löschungen
lassen bereits gestartete Aufträge weiterlaufen.

Windmill führt die Zeitpläne des lokalen Workspace auch bei geschlossenem
Browser aus. Der Hub muss laufen. Für Recherche und Planprüfung muss auch
der [lokale Sprowi-Worker](docs/sprowi.md) verbunden sein. Die Zeitpläne
liegen im Datenvolume unter `schedules/`. Windmill erhält für den Start nur
Kennung und Revision. Eine Änderung am verbundenen Projekt erfordert eine
erneute Bestätigung des Standardplans. Ein offener Vorgänger desselben
Standardplans verhindert den nächsten Start. Freigaben bleiben erhalten.

In der `factory.yaml` genügt an einer KI-Station beispielsweise
`review: {model: claude-sonnet-5-5}` unter `workflows.feature.stations`.
Der Hub verwendet beim Start den Standardanbieter. Dieser muss das gewählte
Modell unterstützen. Mit `provider_id` neben `model` lässt sich ein anderer
verbundener Anbieter festlegen. Ein laufender Auftrag behält seine Auswahl.

Ohne Modellwahl gelten die Vorgaben der Linie. Eine ausdrückliche Wahl auf
der Standardlinie gilt für alle KI-Stationen des Laufs. Die Budgetprüfung
erfolgt zwischen Modellaufrufen. Ein Aufruf kann das Limit überschreiten.
Beim Erreichen des Limits pausiert ein Standardlauf. Sprowi stoppt dann
oder wenn die benötigten Verbrauchsdaten fehlen. Der API-Gegenwert
ist eine Schätzung anhand der hinterlegten Modellpreise.

### Mit Sprowi durch den Factory Hub

[Alte Factory migrieren und die tägliche Ideenrecherche verbinden](docs/sprowi.md)

Über **Gelände** siehst du alle Fabriken auf einem durchgehenden Fabrikboden.
Mit dem Mausrad, zwei Fingern oder **+** und **−** zoomst du. Ziehen oder
die Pfeiltasten verschieben das gesamte Gelände. **Alle einpassen** oder
**0** zeigt wieder alle Fabriken. **Nachtschicht** schaltet die Beleuchtung um.
**Zum Board** bringt dich zurück zu deiner eigenen Anordnung. Der Browser
merkt sich die gewählte Ansicht.

Klicke auf Sprowi, um seine Sprechblase zu öffnen. **Rundgang** führt zuerst
zu offenen Fragen und Freigaben. Über **Weiter** besucht er die nächste Fabrik.
Je nach Fabrik bietet er **Fabrik öffnen**, **Produktionslinien ansehen**,
**Lauf öffnen** oder **Läufe ansehen** an. Schließe die Sprechblase, um den
Rundgang zu beenden.
Bei reduzierter Bewegung wechselt er direkt zur nächsten Fabrik.

Über **Sprowi fragen** oder die Taste `/` siehst du die Fabriken nach
Dringlichkeit. Sprowi versteht lokale Befehle und nutzt die Statusdaten
des gesamten Boards. Du kannst zum Beispiel Folgendes eingeben.

- „Was braucht mich?“ zeigt offene Entscheidungen und gestoppte Läufe.
- „Zeig mir Kursplan“ führt direkt zur passenden Fabrik.
- „Schau mal in die Fabriken“ startet einen automatischen **Kontrollgang**.
  Sprowi besucht bis zu drei Fabriken und meldet anschließend, wo du gefragt
  bist. **Anhalten** beendet den Kontrollgang an der aktuellen Fabrik.
- „Idee für Kursplan: Freie Plätze per Link vergeben“ bereitet die Übergabe
  an Kursplan vor. Unter **Eigene Idee** kannst du auch eine neue Fabrik
  als Ziel wählen.

Solange der Factory Hub geöffnet ist, meldet Sprowi neue Rückfragen, Freigaben,
Stopps und Ergebnisse. Die Meldungen bleiben in diesem Tab. Die Auswahl
einer ausgeblendeten Fabrik hebt den Board-Filter auf. Sprowi genehmigt
keine Pläne und startet keine Aufträge von selbst.

Mit importierten Ideen öffnet **Ideen holen** die Ideenwerkstatt. Wähle
**Idee übernehmen**, dann eine verbundene Fabrik oder **Neue Fabrik**.
Eine neue Fabrik entsteht erst mit **Fabrik anlegen**. Du kannst ein
vorhandenes Repository wählen oder es später verbinden. Sprowi übernimmt
Titel und Dateipfad in den Auftragsentwurf. Ergänze die Details vor dem
Start. Entwürfe bleiben im offenen Tab und gehen beim Neuladen verloren.
Der Rundgang nutzt die vorhandenen Statusdaten und startet keine KI-Aufträge.

### Fabriken anlegen, archivieren und löschen

**Neue Fabrik** nimmt eine Git-Adresse oder eine vorhandene Verbindung an.
Mit einem verbundenen Projektverzeichnis schreibt der Hub das Startup beim
Verbinden in `projects.yaml`. Ein Name allein erzeugt einen Entwurf im Hub.
Ohne Projektverzeichnis bleiben auch Repository-Verbindungen im Hub lokal.

Unter **Fabrik-Eigenschaften** kannst du eine Fabrik archivieren oder nach
Eingabe ihres Namens endgültig löschen. Beide Aktionen entfernen den zugehörigen
Eintrag aus `projects.yaml` und die Fabrik aus der aktiven Übersicht. Unter
**Projektverzeichnis → Fabriken verwalten und Archiv öffnen** kannst du eine
archivierte Fabrik mit ihren bisherigen Einstellungen und Projektfeldern
wiederherstellen. Beende offene Standardläufe und laufende Portfolioaufträge
zuerst. Bei mehrdeutigen Verbindungen bricht der Hub ab.

Löschen entfernt die Fabrik, ihre Standardläufe, Stationsbesuche und zugehörigen
Hub-Chats. Die Git-Repositories, lokalen Projektordner, Deployments, bisherigen
Portfolio-Belege und Windmill-Jobprotokolle bleiben erhalten. Die Registry-Prüfung
kann einen verbliebenen Checkout als unregistriert melden.

- **Lokales Portfolio** mit `--portfolio` nutzt den lokalen Portfolio-Worker.
  Dieser aktualisiert die Datei im Arbeitsverzeichnis und liest Änderungen auch
  von der CLI neu ein. Git-Commit und Push der lokalen Hub-Änderungen bleiben
  beim Eigentümer. Nach dem Update muss auch der lokale Worker den neuen Code
  ausführen. Für neue Einträge wird eine GitHub-Adresse benötigt.
- **Verknüpftes Git-Verzeichnis** verwendet den ausgewählten Branch. Der Hub
  erstellt einen Commit und pusht ihn ohne Force-Push. Ein geänderter Stand
  oder fehlende Schreibrechte führen zu einem Fehler. Aktualisiere das
  Projektverzeichnis vor einem erneuten Versuch. GitHub-SSH-Adressen in der
  YAML werden zum Verbinden in HTTPS-Adressen übersetzt.

Git und Windmill speichern getrennt. Bei einem Verbindungsabbruch nach dem
Schreiben den Verzeichnisstand und die Fabrik im Hub prüfen. Die Tests in
`tests/native/test_catalog_edit.py`, `tests/native/registry.py` und
`tests/native/browser.cjs` prüfen Git-Konflikte, Wiederherstellung, erneuten
Import und die Namensbestätigung im Browser.

### Projekte verbinden

Über **Projektverzeichnis** im Factory Hub verbindest du ein Git-Repository mit
einer `projects.yaml`. Gib die Git-Adresse, den Branch und bei Bedarf einen
Zugriffstoken ein. Der Import liest die Liste `projects` mit `name`, `repo` und
optional `ref` (Standard `HEAD`). Er lässt `tooling` aus. Auch bei einem lokalen
Repository zählt der eingecheckte Stand des gewählten Branches.

Der Factory Hub aktualisiert das Verzeichnis bei geöffneter Übersicht
höchstens einmal pro Minute. **Projekte aktualisieren** lädt es sofort neu.
Bestehende Fabriken werden anhand von Repository und Branch wiederverwendet.
Namen, Konfigurationen und Läufe bleiben erhalten. Bei neuen Fabriken trägt
der Import die Git-Adresse ein. Verbinde das Repository vor dem ersten Auftrag.

Ein gespeicherter Verzeichnis-Token kann nur für Projekt-Repositories auf
demselben HTTPS-Host und Port übernommen werden. Windmill speichert Tokens
verschlüsselt und gibt sie nicht an die Oberfläche zurück. Ein leeres
Tokenfeld behält den Zugang zum unveränderten Verzeichnis. Über die Checkbox
kannst du ihn entfernen.

Bei einem Abruffehler oder ungültigem YAML bleibt die letzte erfolgreiche
Übersicht bestehen. Entfernte importierte Projekte verschwinden vom Board.
Ihre Fabriken und bisherigen Läufe bleiben in der Seitenleiste erreichbar.
Manuell angelegte Fabriken bleiben auch auf dem Board sichtbar.

Repository verbinden, Modellzugang hinterlegen, Auftrag beschreiben und den geprüften Plan freigeben. Kommentarfenster, Enter zum Speichern, Shift+Enter für Zeilenumbrüche, Dateimarkierungen und kompakte Freigaben bleiben erhalten. Die Freigabe wird gegen den konkreten Plan-Digest geprüft. Ein veralteter Plan wird nicht freigegeben.

ChatGPT-Gerätecode-Anmeldungen laufen über die Codex CLI in einem eigenen Windmill-Job: Code vorbereiten, in die Zwischenablage kopieren und anschließend „Weiter zu OpenAI“. Warten, Statusabfragen und Abschluss funktionieren über getrennte Skriptaufrufe. Ein Abbruch beendet nur den zugehörigen Anmeldeprozess. Die tatsächliche Kontofreigabe erfolgt weiterhin bei OpenAI.

Prüfungen laufen mit den Werkzeugen des dauerhaften Workers. Ein fehlender Befehl oder ein erkanntes Ausführungsproblem wird als Umgebungsproblem behandelt und nicht durch wiederholte Code-Nacharbeit kaschiert. Standardmäßig öffnet der Hub nach erfolgreichem Abschluss für GitHub-Projekte einen Draft-PR gegen `main`.
Der GitHub-Zugang braucht Schreibrechte für Contents und Pull requests. Die Ergebnisstation
verlinkt den PR und erlaubt nach Übertragungsfehlern einen erneuten Versuch.
Die [Produktabnahme](docs/product-review.md) speichert standardmäßig nur die Entscheidung. Optional kann eine Linie nach Bestätigung den PR mergen oder einen Entwurf schließen. Lokale Git-Projekte behalten die manuelle Branch-Übertragung.

### Veröffentlichung konfigurieren

Jedes Startup legt diese Werte in seiner eigenen `factory.yaml` fest.
Die initialen Dateien werden normalerweise vom Startup-Template angelegt.
Das Beispiel zeigt die Vorgaben für GitHub. Bei einer bestehenden Datei genügt es,
`publish` im vorhandenen Abschnitt `workflows.feature` anzupassen.

```yaml
version: 1
extends: hub
workflows:
  feature:
    publish: {mode: pull_request, automatic: true, draft: true, target: main}
```

| `publish.mode` | Abschluss |
| --- | --- |
| `none` | Rückmeldung nach dem Review, ohne Ergebnisstation oder Ergebnisbranch |
| `local` | Geprüfter Branch im Hub, ohne Push |
| `branch` | Geprüften Branch übertragen, ohne PR |
| `pull_request` | Branch übertragen und GitHub-PR öffnen |

Mit `automatic: false` startest du eine externe Veröffentlichung manuell am Ergebnis.
Bei lokalen Git-Quellen bleibt die Branch-Übertragung manuell. Die Modi `none`
und `local` erlauben auch dort keinen Push. Die Auswahl gilt für neue Versuche.
Unter „Projekt & YAML“ im Designer steht die wirksame Auslieferung.

Jedes Startup besitzt eine eigene `factory.yaml` und `factory-interface.yaml`.
Das Startup-Factory-Repository enthält das Projektverzeichnis und Werkzeug,
keine gemeinsame Prozessdatei. Der Chat und der Designer lesen ausschließlich
den Prozess aus dem gewählten Git-Branch des Startups. Vor dem Speichern zeigen sie Repository,
Branch, Ausgangscommit und den konkreten Dateiunterschied. Erst die Genehmigung
schreibt einen Commit. Ist der Branch inzwischen weitergelaufen, muss der
Vorschlag erneut geprüft werden. Branchschutz und fehlende Schreibrechte
werden als Fehler angezeigt; es gibt keinen stillen Datenbank-Ersatz.

Die initialen Dateien stammen normalerweise aus dem Startup-Template.
Fehlen sie in einem älteren Projekt, kann der Chat eine ausdrückliche Einrichtung
mit den eingebauten Engine-Standardwerten und passenden Projektaktionen
vorschlagen. Erst die Genehmigung legt die Dateien im Startup an; eine
Workspace-Datei wird weder importiert noch kopiert. Bis beide Dateien im
verwendeten Git-Stand vorhanden und gültig sind, kann kein Feature-Lauf beginnen.
`extends: hub` verwendet die vertrauenswürdigen Engine-Standardwerte.

Fehlt eine der Dateien, zeigen Designer und Auftragsformular die fehlenden
Dateinamen und **Initialisieren**. Die Aktion öffnet den Fabrik-Chat und startet
mit dem ausgewählten Modell eine Analyse von Projektstruktur, Dokumentation
und vorhandenen Testbefehlen. Ohne Modellzugang kann dieser direkt im Chat
verbunden werden. Bei unklaren Befehlen fragt der Agent nach. Er führt keine
Projektbefehle aus und bereitet ausschließlich die fehlenden Dateien vor;
vorhandene Verträge bleiben unverändert. Erst **Änderung genehmigen und in Git
speichern** legt die Dateien an. Danach verschwindet der Einrichtungshinweis.

Frühere Hub-Konfigurationen bleiben gespeichert, haben bei verbundenen
Repositories aber keinen Vorrang mehr. Im YAML-Editor lassen sie sich als
Entwurf laden und nach Prüfung in Git übernehmen. Wurde bisher nur lokal,
auf einen Branch oder nur nach manueller Freigabe veröffentlicht, blockiert
der Hub neue Läufe, bis die betroffenen Einstellungen (`mode`, `automatic`)
unter `workflows.feature.publish` im Startup ausdrücklich festgelegt sind.
`mode: local` oder `mode: none` genügt, um externe Veröffentlichung auszuschließen.
Der Hub speichert weiterhin
Gespräche, Freigaben, Nachweise und die feste Prozesskonfiguration jedes
Auftrags. Bereits gestartete Aufträge ändern sich nicht.

[Entscheidung und Abnahmeszenarien](docs/adr/0006-process-files-in-git.md)

Interne Stationsberichte und Patchkopien bleiben im Hub. Standardmäßig bleibt
auch der erzeugte Plan intern. Mit `planning_documents: include` übernimmt
der Hub ihn in den geprüften Branch. `branch_prefix` und `commit_prefix`
legen die Namenskonventionen fest. `body` ist eine Textvorlage für GitHub.
Verfügbar sind `$title`, `$summary`, `$files`, `$checks`, `$notes`, `$run_id`
und `$sha`. Ein wörtliches Dollarzeichen schreibt man als `$$`.

Für wiederkehrende PR-Hinweise kann ein Startup beispielsweise die Ressource
`release.notes: {path: docs/review-notes.md}` unter `resources` in
`factory-interface.yaml` eintragen und `notes_resource: release.notes` unter
`workflows.feature.publish` setzen. Der Inhalt erscheint über `$notes` im PR.
Nur zur Veröffentlichung vorgesehene Texte auswählen. Die Prüfungen stammen
aus den zugeordneten Aktionen des Startups. Rohprotokolle bleiben intern.

Bei älteren Läufen ohne separat geprüften Liefercommit einen neuen Versuch
starten. Bei identischer Basis, Aufgabe, Freigabe, Prüfumgebung und
unverändertem geprüften Code beginnt der Versuch mit neuen Prüfungen und
Review. Eine geänderte Veröffentlichung allein erfordert keine erneute
Implementierung. Bereits bestehende PRs werden nicht überschrieben.

### Ergebnisse verknüpfen

Im Designer einer Git-Fabrik **Ergebnisse verknüpfen** öffnen, die Integrationslinie
aktivieren und speichern. Zwei abgeschlossene Läufe derselben Fabrik auswählen.
Der Hub prüft die Übergaben und fixiert beide Liefercommits. Dieselbe Auswahl
öffnet den vorhandenen Versuch. Ein neuer Versuch übernimmt die Quellen und
braucht standardmäßig einen neuen Plan mit Freigabe.

Optional startet die Linie nach jeweils zwei neuen geprüften Übergaben automatisch.
Vorherige Ergebnisse bleiben manuell auswählbar. Integrationsläufe lösen selbst
keine weitere Integration aus. Die Einstellung ist pro Fabrik standardmäßig aus.

In der Fabrikübersicht zeigt die Karte **Integrationslinie** die Zahl der Stationen
und offenen Läufe. Ein Klick öffnet den aktiven Lauf oder bei Leerlauf die
Auswahl der Ergebnisse. Die Laufansicht zeigt die Quellen und die Station **Zusammenführen**. Nach der
Freigabe oder der Prüfung beider Quellfreigaben kombiniert Git die Änderungen. Die Umsetzung löst Textkonflikte und prüft
das Zusammenspiel. Bei mehrdeutigen Dateioperationen oder Konfliktmarkierungen
in der fertigen Änderung stoppt der Lauf. Die gewählten Prüfungen, Reviews und
Übergaberegeln der Standardlinie gelten für den gemeinsamen Stand. Ein gemeinsamer
PR enthält einen neu geprüften Liefercommit und verweist auf beide Quellen.
Die ursprünglichen Branches und PRs bleiben bestehen. Wird der Zielbranch vor
der Veröffentlichung weiterentwickelt, ist ein neuer Versuch erforderlich.

#### Freigaben der beiden Quellen übernehmen

In der startup-eigenen `factory.yaml` kann neben `workflows.feature` und der
Auslieferung eine eigene Linie für bereits geprüfte Lieferungen stehen.
Das folgende Beispiel ergänzt den vorhandenen Abschnitt `workflows`.

```yaml
workflows:
  integration:
    approval: source_approvals
    start: analyze
    stations:
      analyze:
        uses: analyze_conflicts
        on: {pass: implement, questions: analyze, failed: stop}
      implement:
        uses: merge_candidates
        on: {pass: verify, failed: stop}
      verify:
        uses: feature.verify
        on: {pass: review, failed: implement}
      review:
        uses: feature.review
        on: {pass: result, revise: implement, failed: stop}
      result:
        uses: feature.result
        on: {pass: complete, failed: stop}
```

Der Hub bindet beide menschlichen Planfreigaben an die ausgewählten Git-Stände.
Fehlt ein Nachweis oder passt der Plan nicht mehr, stoppt die Integration.
Die Konfliktanalyse kann bei Unklarheiten eine Rückfrage stellen. Nach der
Antwort setzt sie die Analyse fort. Ein neuer Brief und ein zweites Planreview
entfallen. Für die gemeinsame Änderung laufen Tests und Review erneut.
Die normalen Nacharbeitsgrenzen gelten auch hier.

Die Linie benötigt einen gemeinsamen Build und eine aktive Übergabe. Die IDs
für Build, Prüfungen, Reviews und Übergabe folgen der Standardlinie. Zusätzliche
Pflichtprüfungen müssen in derselben Reihenfolge mit `uses: feature.<ID>`
aufgeführt sein. Ohne diesen Abschnitt oder mit `integration: false` gilt
wieder die vollständige Planung. Welche Ergebnisse zur Integration gelangen,
bestimmt die Auslieferungsregel separat.

### Übergabe nach Prüfergebnis steuern

Ein Startup kann in seiner `factory.yaml` festlegen, welchen Weg ein
geprüfter Liefercommit nimmt. Unter **Standardlinie → Ergebnisse verknüpfen**
zeigt der Designer die möglichen Wege. Im Auftrag siehst du die tatsächlich
besuchten Stationen, ihre Ergebnisse und das jeweilige Ziel.

```yaml
version: 1
extends: hub
workflows:
  feature:
    stations:
      result:
        on: {pass: merge_probe}
      merge_probe:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: publish, failed: stop}
```

Die bestehende Station `result` stellt den geprüften Commit bereit.
`merge_probe` und `combine` sind selbst gewählte Stationsnamen. Nur `uses`
bestimmt, welche Operation ausgeführt wird. Jede Kante darf auch die längere
Schreibweise `clean: {to: publish}` verwenden. Die vorhandenen Stationen für
Freigabe, Tests, Review und begrenzte Nacharbeit behalten ihre Pflichtwege.

- `publish` und `complete` schließen die Prüfung ab. Die bestehende
  Veröffentlichungseinstellung entscheidet weiterhin über lokalen Abschluss,
  Branch oder Pull Request. Die Regel erteilt keine Merge- oder Deploymentfreigabe.
- `stop` hält die Auslieferung an. Auch manuelles Veröffentlichen bleibt
  gesperrt. Technische Fehler müssen zu `stop` führen.
- `workflow` kann die Integrationslinie aufrufen. Nur ein Git-Konflikt liefert
  die beiden erforderlichen Eingaben. Der Quelllauf zeigt den Start und
  verlinkt den neuen Lauf. Erst die konfigurierte Freigabe und frische Prüfungen
  samt Review ermöglichen `completed`. Mit `completed: stop` bleibt auch das gemeinsame
  Ergebnis lokal. Ein erneuter Versuch behält diese Entscheidungsvorgabe.

#### Eine weitere Station einfügen

Um beispielsweise Änderungen an der Infrastruktur grundsätzlich lokal zu
halten, ersetze im Beispiel den Einstieg bei `result` und füge `scope` hinzu.
Die übrigen Stationen bleiben stehen.

```yaml
      result:
        on: {pass: scope}
      scope:
        uses: changed_files
        paths: ['deployment/*', '.github/workflows/*']
        on: {matched: stop, unmatched: merge_probe, failed: stop}
```

Ein Treffer genügt. Die Prüfung vergleicht den Liefercommit mit seiner Basis
und berücksichtigt bei Umbenennungen beide Pfade. Groß- und Kleinschreibung
zählen. `*` erfasst beliebig viele Zeichen einschließlich Schrägstrichen,
`?` ein Zeichen. Das ist eine Auslieferungsregel, keine Schreibberechtigung.

Der Hub prüft vor dem Start alle Ziele, Ergebnisse und Eingaben. Im
Auslieferungsteil sind nur erreichbare, zyklenfreie Wege mit höchstens 64
Stationen und höchstens einer Integrationsstation zulässig. Die Operationen
laufen im Windmill-Abschlussschritt. Die Integration erhält einen eigenen
Windmill-Lauf. Ein neuer Operationstyp benötigt eine Implementierung im Hub.

#### Eine eigene Produktionslinie aufrufen

In der Fabrikübersicht kannst du den [isometrischen Fabrikplan](docs/adr/0005-isometrische-fabrik.md)
verschieben und zoomen. Wähle eine Maschine, um die möglichen Ausgänge
zu sehen. Die Karte zeigt die aktuelle Konfiguration. Der einzelne Lauf
behält seinen damaligen Weg.

Dieses Beispiel für eine Projektdatei fasst die Lieferprüfung in einer
eigenen Linie zusammen. Bei einem konfliktfreien Ergebnis geht der Auftrag
direkt zum Abschluss. Nur ein Konflikt startet die Integrationslinie.

```yaml
version: 1
extends: hub
workflows:
  feature:
    stations:
      result:
        on: {pass: handover}
      handover:
        uses: workflow
        workflow: release
        on: {completed: publish, failed: stop}
  release:
    label: Auslieferung
    start: merge_probe
    stations:
      merge_probe:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: publish, failed: stop}
```

Benannte Linien laufen im selben Auftrag. Sie können weitere Linien aufrufen.
Bei Erfolg geht es am Ausgang `completed` des Aufrufers weiter. Die Grenze
von 64 Stationen gilt einschließlich aller aufgelösten Aufrufe. Nach einer
asynchronen Integration sind nur Abschluss oder Stopp möglich.

#### Aus einem Experiment einen Auftrag machen

Ergänze unter `workflows` auf derselben Ebene wie `feature` folgenden Eintrag.

```yaml
  experiment:
    on:
      approved: {workflow: feature}
```

Nach erfolgreicher Messung und Bestätigung kannst du einmalig einen eigenen
Feature-Auftrag starten. Er durchläuft die reguläre Freigabe und Prüfung.
Mit `approved: false` schaltest du eine geerbte Übergabe aus.

#### Vererbung und bisherige Regeln

Im vollständigen Hub-Dokument stehen die neuen Stationen unter
`routing.stations` mit `routing.start: merge_probe` anstelle von
`result.on.pass`. Diese Form ist auch unter `workflows.feature.routing`
zulässig. Verwende pro Ebene nur eine Schreibweise. Das Projekt kann
eine geerbte Regel als Ganzes ersetzen oder mit `routing: false` abwählen.
Dann greifen wieder die Einstellungen für verknüpfte Ergebnisse im Designer.
Bestehende `release_check`-Regeln und gespeicherte Läufe bleiben gültig.

#### Wie der Git-Vergleich entscheidet

Die Operation `git_merge` vergleicht den neuen Stand mit den neuesten geprüften
Ergebnissen anderer Aufträge derselben Fabrik, desselben Repositories, Zielbranches
und Basiscommits. Bereits verwendete Eingaben werden übersprungen. Der Vergleich
nutzt die lokale Git-Historie. Der Status externer PRs wird nicht abgefragt.
Auch Änderungen in derselben Datei können konfliktfrei sein. Inhaltliche
Unverträglichkeiten ohne Git-Konflikt erkennt diese Prüfung nicht.

- `clean` führt die konfigurierte Übergabe aus oder hält sie mit `stop` an.
- `conflict` kann die Integrationslinie starten oder die Übergabe anhalten.
  Bei mehreren Konfliktpartnern entscheidet der Mensch über die Auswahl.
- `failed` sperrt die Veröffentlichung. Eine technisch fehlgeschlagene Prüfung
  ist kein Beleg für einen Konflikt.

Bereits erstellte PRs bleiben offen. Die Integrationslinie startet keine weitere
Integration. Die Laufansicht zeigt die Entscheidung und das Ziel.
Die Regel ersetzt die automatische Paarbildung für diese Versuche.

### Standardlinie bearbeiten

Wähle in der Fabrik **Standardlinie** und im Designer **Linie bearbeiten**. Die Vorschau zeigt die Stationen und Übergänge
deiner Fabrik. Teile den Build in Backend und Frontend auf oder fordere eine zweite
Meinung an. Lege fest, wie oft eine Änderung zur Nacharbeit zurückgehen darf. Die
menschliche Freigabe, die Projektprüfungen und mindestens ein Code-Review bleiben
Pflicht. Erst nach der Übernahme gilt die Linie für neue Aufträge und neue Versuche.
Laufende Aufträge behalten ihre bisherige Linie.

Im Designer wählst du pro KI-Station unter **Auftrag & Modell** den Zugang,
das Modell und **Thinking**. Neue Aufträge und Versuche verwenden ohne eigene
Vorgabe `medium`. Wähle **Standard des Modells**, wenn der Anbieter die Stufe
selbst bestimmen soll oder das Modell keine Thinking-Stufen unterstützt.

Im Lauf zeigt die Stationsliste Modell und Thinking. Klicke auf eine KI-Station
und dann auf **Ändern**, um beide Werte nur für diesen Lauf zu speichern.
Die Änderung greift beim nächsten Besuch dieser Station. Unter **Prozess
anschauen → Ergebnis & Besuchsdetails** bleiben die Werte jedes Besuchs sichtbar.
Bei älteren und beendeten Läufen öffnet **Vorgabe ändern** die Einstellungen
für neue Aufträge und Versuche dieser Fabrik.

Unter **Projekt & YAML** findest du Anweisungen, Nachweise und Limits. Die
[Konfigurationsanleitung](docs/station-contracts.md) erklärt, wie du die Linie
im Portfolio oder im Startup versionierst und wie die Einstellungen zusammenwirken.

## Dauerhafte Worker mit Docker Compose

```sh
python3 scripts/start-compose.py
```

Compose startet PostgreSQL, Windmill, dauerhafte Projekt-/Bedien-Worker und die statische Oberfläche. Die Erstinstallation ersetzt das Windmill-Standardpasswort und richtet Skripte, Flow und UI-Zugang ein. Daten liegen unter `.local/compose`; der UI-Schlüssel dort heißt ebenfalls `native-ui-token`.

RAM wird am Worker eingestellt, beispielsweise in `.local/compose.env`:

```dotenv
FACTORY_WORKERS=4
FACTORY_CONTROLS=2
FACTORY_WORKER_MEMORY=1g
FACTORY_CONTROL_MEMORY=512m
```

Anschließend `docker compose --env-file .local/compose.env up -d worker control` ausführen. Änderungen können Worker neu starten; laufende Arbeit vorher abschließen. Windmill startet je Container einen Worker. Die Standardwerte verteilen 4 GiB auf vier Projekt-Worker und 1 GiB auf zwei Bedien-Worker. Die Speicherwerte gelten **pro Container**. Prüfe bei einem Upgrade die bisherigen Werte in `.local/compose.env`, damit sich das Gesamtlimit nicht ungewollt vervielfacht. Für speicherintensive Jobs kannst du die Anzahl reduzieren und den Speicher pro Container erhöhen.

`Worker.Dockerfile` enthält Python, Node/npm, Git, Codex, mise, uv und grundlegende Build-Werkzeuge. Projektabhängige Dienste oder zusätzliche Systempakete müssen dort ergänzt werden. Lokale Git-Quellen müssen für die Compose-Worker unter demselben Pfad eingebunden sein; alternativ HTTPS-Remotes verwenden. `HOME` liegt auf dem ausführbaren persistenten Datenträger, nicht auf einem `noexec`-tmpfs.

Die Compose-Konfiguration ist validiert. Ein vollständiger Neubau dieses Images wurde auf dem vorliegenden Host nicht durchgeführt; die laufende Umstellung wurde mit den lokalen Windmill-Workern geprüft.

## HTTPS und Zertifikate im Worker

Windmill startet Jobs mit einer bereinigten Umgebung. Der Installer übernimmt deshalb die Zertifikatspfade ausdrücklich in die Skripte: `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE` und `NODE_EXTRA_CA_CERTS`. Ohne explizite SSL-Vorgabe verwendet er auf Linux den vorhandenen System-Zertifikatsspeicher `/etc/ssl/certs/ca-certificates.crt`. Zertifikats- und Hostnamenprüfung bleiben aktiviert.

Bei einem eigenen Zertifikatsspeicher `SSL_CERT_FILE` vor der Installation auf dessen absoluten Pfad setzen. Die Datei muss auf allen beteiligten Workern verfügbar sein; in Compose muss die CA im Worker-Image installiert oder dort eingebunden werden. Fehlende explizite Pfade brechen die Installation ab. Nach Änderungen den Installer erneut ausführen. Bereits gestartete Flows behalten ihre Skriptversion; einen wegen Zertifikaten gestoppten Auftrag über **Erneut versuchen** als neuen Lauf starten.

## Installation aktualisieren / Altbestand importieren

```sh
.venv/bin/python scripts/install-windmill-native.py --workspace factory --data .local
```

Der Installer verwendet einen vorhandenen `WM_TOKEN` oder meldet sich mit dem lokalen Windmill-Administratorkonto an. `--base-url` und `--password-file` erlauben eine andere Instanz. `--import-legacy` übernimmt die vorhandene `.local/factory.sqlite` einmalig, ohne existierende native Datensätze zu überschreiben. Den alten Server vorher beenden, damit keine weiteren Schreibzugriffe stattfinden.

Die abgeschlossene lokale Migration hat **1 Projekt, 2 Fabriken, 7 Läufe und 65 Prozessbesuche** übernommen. Historische Läufe werden nicht automatisch neu gestartet. Der wartende Lauf `86966163c39a` ist mit ursprünglichem Status archiviert; er kann über „Erneut versuchen“ einen neuen Windmill-Lauf mit neuer Planfreigabe erhalten. Git-Spiegel, Artefakte und Kontodaten blieben an ihren bisherigen Orten.

Das Datenbankabbild und der vorige Stand liegen lokal unter `.local/before-native-windmill/`; der ausgebaute Backend-Code und seine alten Tests unter `.local/retired-factory-backend/`. Diese Verzeichnisse enthalten private Daten und gehören nicht in ein öffentliches Repository. Die alte SQLite-Datei wird von der neuen Laufzeit nicht mehr benutzt.

## Prüfen

```sh
.venv/bin/python -m pytest -q
.venv/bin/ruff check windmill_factory tests/native
npm run test:evidence
npm run test:browser
```

`node tests/factory-floor-browser.cjs` prüft die Fabrikübersicht auch in der CI.
Der Test liest die erwarteten Linien aus einer aufgelösten YAML-Konfiguration
und vergleicht Namen und IDs mit Fabrikplan und Karten sowie deren Anzahl mit
dem Zähler. Er öffnet eine eigene Linie bei ausgeblendetem Plan und prüft die
Beschriftung der Standardlinie im Designer.

`test:evidence` öffnet die [Prüfnachweise](docs/verification-evidence.md),
die Auswertung und den Review-Vergleich in Chromium. Dafür genügen die
lokalen Modell- und Windmill-Testgegenstellen. Der
[Suchrundgang](demos/engine-search/README.md) startet zusätzlich eine
eigene Windmill-Instanz mit zwei Beispielfabriken.

Für den Rundgang und beide Ideenübergaben genügt mit installierten
Entwicklungsabhängigkeiten und Chromium auch `node tests/sprowi-browser.cjs`.
Dieser Browsertest verwendet lokale Antworten an der Windmill-Schnittstelle.

Die Integrationstests benötigen die laufende lokale Windmill-Instanz. Sie verwenden ausschließlich den separaten Workspace `factory-native-test`, temporäre Git-Repositories und lokale Modell-/Codex-Testgegenstellen. Sie testen echte native Jobs und Flows: Planung, Freigabe, veraltete Entscheidungen, Rückfragen, Planrevision, Nacharbeit, Schleifenlimit, Abbruch, unerlaubte Schreibpfade, Gerätecode-Anmeldung und die Browseranbindung. Es entstehen keine bezahlten Modellaufrufe.

Bei einem separat installierten Browser `CHROMIUM_PATH` setzen. Die Kommentar-/Status-Browsertests verwenden kontrollierte Fachdaten über die echte native API-Anbindung der Oberfläche.

## Anforderungsnachweise

Öffne einen abgeschlossenen Lauf und wähle **Anforderungsnachweise → Jetzt
lokal auswerten**. Die Factory liest Plan, Git-Stand und die letzte gültige
Prüfkette. Sie speichert einen eigenen Bericht im Hub, ohne ein Modell zu
starten oder eine Freigabe zu verändern. **Test zugeordnet** führt zur
Quelle des Tests. Das Urteil über das tatsächliche Verhalten bleibt separat.
[Anleitung und Grenzen der Auswertung](docs/requirement-evaluation.md)

### Frühere Versuche vergleichen

Unter **Monitoring** kannst du eine Fabrik auswählen. Die Tabelle
**Versuche desselben Auftrags** verlinkt den unmittelbaren Vorgänger und
seinen Nachfolger. Vergleiche Nacharbeit, Dauer, Eingriffe und Git-Basis.
Achte auf den Einstieg unter der Lauf-ID. Wer mit einem geprüften Kandidaten
wieder einsteigt, spart die Planungszeit. Eine einzelne schnellere
Wiederholung belegt noch keine Verbesserung der Linie. Bei fehlenden
Messwerten siehst du einen Strich. Offene Versuche sind gekennzeichnet.
Ohne verknüpfte Versuche entfällt die Tabelle.

## Review-Varianten vergleichen

Die [lokale Vergleichsdemo](docs/review-comparison.md) zeigt gepaarte
Review-Versuche für dieselbe Suche in der Factory. Sie zeigt den Score
neben einem zurückgehaltenen Verhaltenstest, Fehlalarmen und Abbrüchen.

## Produktexperimente

Das [Produktexperiment](docs/product-experiment.md) hat einen eigenen reproduzierbaren
Browsertest mit echten Windmill-Jobs und einer lokalen Vorführung.

## Verbrauch eines Laufs

Bei neuen Läufen der Standardlinie zeigt die Kopfzeile Tokens und API-Gegenwert.
Öffne die Anzeige für Summen je Station und die Station für Modell, Dauer und
einzelne Aufrufe. Die Ansicht aktualisiert sich mit dem Lauf alle fünf Sekunden.
Ein weiterer Besuch derselben Station zählt mit. Ein neuer Versuch hat eigene
Summen. Der Designer und Verbindungstests laufen außerhalb des Auftrags.

Die Factory speichert pro Aufruf einen lokalen Datensatz unter
`jobs/<step>/usage/` ohne Prompt, Antwort oder Zugangsdaten. Die Eingabe enthält
Cache-Lese- und Schreibvorgänge, die Ausgabe enthält Reasoning, soweit gemeldet.
Fehlende Details können in den Gesamtsummen enthalten sein. Fehlende Summen oder
Tarife erscheinen als unbekannt oder anteilig. Bei Abbruch können noch Antworten
ausstehen. Bei Sprowi erscheinen die verfügbaren Summen nach dem Planreview
im Bericht und nach neuer Recherche in der Ideenwerkstatt.

Der [Preiskatalog](windmill_factory/usage.py) enthält ausgewählte Standardtarife für Text
in USD pro Million Tokens, mit fünf Minuten Cache-Schreibdauer bei Claude.
Quellen sind die [OpenAI-Modellseiten](https://developers.openai.com/api/docs/models/gpt-6.2-sol),
[Claude-Preise](https://platform.claude.com/docs/en/about-claude/pricing) und der
[EZB-Referenzkurs vom 11.12.2026](https://www.ecb.europa.eu/stats/exchange/eurofxref/shared/pdf/2026/12/20261211.pdf).
Tarife und Wechselkurs werden im Katalog manuell versioniert. Die Standardlinie
speichert den Stand beim Start. Der API-Gegenwert ist eine Schätzung ohne
Sondertarife, Zuschläge für langen Kontext, Tools oder Steuern. Gemeldete
USD-Beträge und Credits erscheinen separat.

Tests für diese Abläufe stehen in `tests/native/smoke.py`, `tests/native/login.py`,
`tests/native/test_station_effort.py`, `tests/native/test_portfolio_review.py`
und `tests/status-browser.cjs`. Reale Abrechnungen sind nicht Teil der Tests.

## Budgets und Pausen in der Standardlinie

Im Designer öffnest du die Fabrik oder eine KI-Station und wählst **Budget**.
Du kannst Tokens, Euro oder beides begrenzen. Leere Felder erben die Vorgaben.
Ohne Vorgabe gibt es kein Limit. Unter **Budgets für diesen Lauf** kannst du
einzelne Werte für einen neuen Auftrag ändern. Eine Wiederholung startet mit
neuen Zählern und den ursprünglichen Auftragsvorgaben. Freigaben während
einer Pause gelten nur für den laufenden Versuch.

Beispiel für die `factory.yaml` eines Startups, mit frei gewählten Beträgen

```yaml
version: 1
extends: hub
workflows:
  feature:
    limits:
      budget:
        max_cost: 10
        max_tokens: 750000
        warn_at_percent: 80
    stations:
      implement:
        budget:
          max_cost: 6
          max_tokens: 500000
```

Der Eurobetrag basiert auf dem API-Gegenwert des Aufrufs, bei fehlendem
Tarif ersatzweise auf den gemeldeten USD-Kosten. Der Kurs bleibt für den
Versuch fest. Die Anzeige warnt standardmäßig ab 80 Prozent. Wiederholte
Besuche derselben Station zählen zusammen. Für jeden Lauf führt Windmill
die Modellaufrufe der Standardlinie nacheinander aus. Der Hub prüft vor und
nach jedem Aufruf die gesetzten Limits. **Ein einzelner Aufruf kann das
Budget überschreiten.** Die Abrechnung des Anbieters kann abweichen.

Sobald ein Limit erreicht ist, wartet der Lauf bis zu 30 Tage unter **Du bist
dran**. Der Worker gibt seinen Platz frei. Checkout, Gespräch, noch nicht
ausgeführte Modellantwort und Fortschritt bleiben in der privaten Laufzeit
gespeichert. Die Datei `jobs/<step>/budget-resume.json` enthält den Kontext
für die Fortsetzung und gehört nicht ins Repository. Gib für alle erreichten
Limits neue Gesamtwerte über dem Verbrauch ein oder beende den Lauf.
Fehlen Messdaten für ein gesetztes Limit, kannst du dieses Limit ausdrücklich
für den Rest des Laufs aufheben oder den Lauf beenden. Planfreigaben bleiben
separat. Alte Läufe, Designer-Chat und eigenständige Sprowi-Jobs behalten
ihre bisherigen Regeln.

Die Tests in `tests/native/smoke.py` prüfen mehrere Pausen desselben Laufs,
veraltete Entscheidungen und den Abschluss bis zum geprüften Git-Ergebnis.
`tests/status-browser.cjs` prüft die Budgetfelder, das Speichern im Designer
und die Freigabe. Die Git-Vererbung prüft `tests/native/test_contracts.py`.

## Produktvision

[Von der Idee zum beobachtbaren Experiment](VISION.md) beschreibt die
Aufgaben von Sprowi, Factory Hub und Startup-CLI. Zum Ausprobieren siehe
[Recherche und Übergabe](docs/sprowi.md#vom-recherchelauf-zum-auftrag).

### Updates auf GitHub

Dependabot prüft Docker-Images, Python, npm und GitHub Actions wöchentlich.
Sicherheitsupdates laufen unabhängig davon. Den Git-Verweis in der ADD-Zeile
von `Windmill.Dockerfile` prüft [Watch Windmill releases](.github/workflows/windmill-watch.yml)
täglich um 05:23 UTC und bei manuellem Start auf main. Für die neueste stabile
Version erscheint ein Issue mit Versionsvergleich und Release Notes. Möglicherweise
zutreffende Sicherheitsmeldungen erhalten je ein eigenes Issue mit dem Präfix
`[Security]`, auch ohne neue Version. Unklare Versionsbereiche bitte manuell
prüfen. Geschlossene Meldungen werden für denselben Tag bzw. dieselbe GHSA
nicht erneut angelegt. Der Workflow aktualisiert die Laufzeit nicht automatisch.

Lokaler Probelauf mit angemeldeter GitHub CLI: `python3 scripts/windmill_watch.py`.

## Markenfarben

Die Website pflegt die [Farbvarianten und Logos](https://github.com/Deploy-your-Startup/deploy-your-startup-website/tree/main/frontend/brand).
Kopiere die exportierte Datei `frontend/public/brand.css` als `static/palette.css` in den Hub.
Der Hub lädt sie lokal ohne Zugriff auf die Website. Zum Umschalten im Hub genügt
`data-brand="blue"` oder `data-brand="gold"` am HTML-Wurzelelement in `static/index.html`.
Ohne Attribut gilt die exportierte Vorgabe. Die Farben der Maschinen und der
Auftragszustände bleiben davon unabhängig.

### Bilder in der automatischen Abnahme

Für eine ausgewählte `checks.*`-Aktion mit `evidence` kann das Projekt in
`factory-interface.yaml` zusätzlich `review_images: true` setzen. Das erlaubt
die Übertragung der Vorher- und Nachherbilder an den Modellanbieter der
Reviewstation. Nur synthetische Daten verwenden und ein bildfähiges Modell wählen.
Ohne diese Option bleiben die Bilder aus den Modellanfragen heraus.
Der Worker prüft die Belege am Liefercommit und bindet die PNGs bei jedem
Reviewaufruf in der Reihenfolge der Szenen ein. Bei abweichenden Hashes
stoppt die Prüfung. Freigaben und Veröffentlichung bleiben unverändert.

### Freigaben unter Windmill OSS 1.910

Die authentifizierte Hub-Aktion prüft die Entscheidung und fordert für den
aktuellen Warteschritt eine native Windmill-Signatur an. Die UI erhält keine
Signatur. Der Flow prüft die Entscheidung und den Planstand beim Fortsetzen
erneut. Die separate Windmill-Option für angemeldete Genehmiger verlangt in
diesem Build Enterprise. Bereits gestartete Flows behalten ihren bisherigen
Graphen. Bei einem dort blockierten Freigabeschritt ist ein neuer Versuch nötig.
