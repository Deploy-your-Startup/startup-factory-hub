# Factory-Oberfläche für Windmill

[Portfolio-Durchstich mit projektspezifischen Produktionsstrecken](docs/portfolio-pilot.md)

Die bisherige Factory-Oberfläche läuft direkt auf Windmill. Es gibt keinen separaten Factory-HTTP-Server, keine eigene Warteschlange und keinen eigenen Scheduler. Windmill-Flows steuern Planung, Rückfragen, Freigabe, Umsetzung, Prüfungen, Nacharbeit und Abschluss.

## Ziel für die selbst gehostete Factory

Jeder Owner betreibt eine eigene Instanz. Für den Umbau gilt das [Produktkonzept der AI Factory](https://deploy-your-startup.com/ai-factory/). Die Standardlinie hat zehn Stationen. Eine Factory kann ihren Build aufteilen, den Planreview weglassen und einen oder zwei Code-Reviews durchlaufen. Die folgenden Punkte beschreiben das längerfristige Ziel.

- **Eine editierbare Linie.** Eine versionierte Definition bestimmt Stationen, Übergänge, Modelle, Skills, Runden und Budget. Designer und Coach zeigen Änderungen als Vorschlag. Nach der Übernahme müssen die gezeichnete und die von Windmill ausgeführte Linie übereinstimmen. Jeder Lauf behält seinen Stand.
- **Eine Schnittstelle pro Startup.** Die Linie fragt Aktionen und Dokumente mit Namen an. Das Startup liefert über seine `startup-interface.yaml` die passenden Kommandos, Testreports und Reviewregeln aus einem festen Commit. Fehlt ein benötigter Eintrag, meldet die Factory das vor dem ersten Modellaufruf.
- **Ein nachvollziehbarer Lauf.** Der Owner gibt Brief und Szenarien vor dem Build frei. Die Prüfung läuft isoliert auf einer frischen Kopie. Zu jedem Szenario gehört ein bestandener Test. Befunde gehen mit ihrem Nachweis in eine begrenzte Nacharbeit. Ein unabhängiges Review geht der Übergabe des geprüften Patches voraus. Der Owner entscheidet über PR und Merge.

Die Halle soll für jeden Besuch Eingaben, tatsächliche Schritte, Ausgaben und die nächste Übergabe zeigen. Festgehaltene Einstellungen, Runden, Zeit und gemessene Nutzung machen Versuche vergleichbar. Fehlende Messwerte erscheinen als unbekannt. Die Portfolioübersicht führt in die Halle des jeweiligen Startups.

## Ein Startup verbinden

[Stationen und Projektfunktionen](docs/station-contracts.md) erklärt die
beiden YAML-Dateien. Neue Aufträge benötigen eine versionierte
`startup-interface.yaml`. Die gemeinsame `factory.yaml` und die optionale
Projektdatei bestimmen, welche Aktionen und Nachweise der Hub verwendet.

## Frische Installation aus GitHub

Voraussetzungen: Git, Python 3 und Docker mit BuildKit und Compose ab 2.17 (gemeinsame Build-Kontexte).

```sh
git clone https://github.com/Deploy-your-Startup/startup-factory.git
cd startup-factory
python3 scripts/start-compose.py
```

Beim ersten Start lädt Docker die Windmill-Binary für Linux (arm64 oder amd64) automatisch aus [GHCR](https://github.com/orgs/Deploy-your-Startup/packages/container/package/windmill-oss). Dafür ist kein Registry-Login nötig. Der in [compose.yaml](compose.yaml) festgelegte SHA-256-Digest gilt für den Server und beide Worker. Docker baut die Laufzeitumgebung lokal auf. Bei einem Downloadfehler den Start wiederholen.

Wir kompilieren Windmill v1.600.0 aus den unveränderten öffentlichen Quellen ohne Enterprise-Funktionen. Die Binary steht unter der AGPLv3. Die [Quellen und Bauanleitung](WINDMILL-SOURCE.md) sind frei zugänglich. Lizenztexte und Hinweise liegen unter `/usr/share/doc/windmill/`. Für einen eigenen Build aus dem Quellcode im Abschnitt `services.windmill.build` den Eintrag `args.WINDMILL_DIST` entfernen und den Hub erneut bauen.

Die zum Windmill-Paket gehörenden Build-Dateien [Windmill.Dockerfile](Windmill.Dockerfile), [windmill-notices.py](scripts/windmill-notices.py), [windmill.yml](.github/workflows/windmill.yml) und [WINDMILL-SOURCE.md](WINDMILL-SOURCE.md) dürfen unter der [GNU AGPL Version 3](https://github.com/windmill-labs/windmill/blob/ce45cf442a19dec4fb6b877b7ae760ca8288fdd7/LICENSE-AGPL) verwendet, geändert und weitergegeben werden. Das gilt auch für die Fassungen dieser Dateien in den zugehörigen Paketversionen. Diese Freigabe beschränkt sich auf die genannten Dateien.

Danach `http://localhost:8787/` öffnen und den Schlüssel aus `.local/compose/native-ui-token` verwenden. Der Start erstellt Windmill, dauerhafte Worker und die Factory-Oberfläche und installiert die Skripte und den Workflow. Repository-Verbindungen, Konten und Aufträge richtest du anschließend in der Oberfläche ein.

Die lesbare native Flow-Definition liegt unter [`windmill/order.flow.json`](windmill/order.flow.json). Sie wird aus [`windmill_factory/flow.py`](windmill_factory/flow.py) erzeugt und enthält keine lokalen Skripthashes oder Zugangsdaten. Die referenzierten Skripte werden durch den Installer bereitgestellt. Nach Ablaufänderungen `python3 scripts/export-windmill-flow.py` ausführen; `--check` prüft, ob der Export aktuell ist.

## Lokal öffnen

Die bereits umgestellte Instanz läuft auf **Port 8787**:

```sh
python3 scripts/open-local.py
```

Das öffnet einen persönlichen Zugangslink. Alternativ den Inhalt von `.local/native-ui-token` in das Anmeldefeld einfügen. Der frühere Factory-Schlüssel gilt nicht für die neue Windmill-Anbindung. Der neue Schlüssel darf die Factory-Skripte ausführen und Jobzustände lesen; er ist kein unbeschränkter Windmill-Administratorschlüssel. Die Oberfläche speichert ihn nur in der Browsersitzung.

Neustart der vorhandenen lokalen Installation:

```sh
.venv/bin/python scripts/start-local-runtime.py
.venv/bin/python scripts/serve-local.py --restart
```

Windmill läuft auf Port 8800, seine internen Worker-Endpunkte auf 8801/8802. Diese Installation verwendet auf dem ARM-Host mit 16-KiB-Seiten den bereits eingerichteten QEMU-Startpfad. `start-local-runtime.py` setzt diese vorhandenen Binärdateien voraus. Eine neue Installation nutzt den Compose-Weg unten.

## Architektur

```mermaid
flowchart LR
    Browser[Factory-Oberfläche] --> Web[Statische Dateien und API-Proxy :8787]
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
- **Ablauf:** `windmill_factory/flow.py` beschreibt native Windmill-Verzweigungen, Schleifen und Suspend-/Resume-Schritte. Für jeden Auftrag wird ein Flow mit festgehaltenen Skriptversionen erzeugt. Die Python-Funktionen bearbeiten nur ihren jeweiligen Schritt; sie entscheiden nicht über den nächsten Job.
- **Fachdaten:** Factories, Projekte, Läufe und Prozessbesuche sind Windmill-Ressourcen; Zugangsdaten darin verweisen auf verschlüsselte Windmill-Secret-Variablen. Die Laufdaten bilden den sichtbaren Zustand ab. Windmill kontrolliert die Ausführung und den Abbruch.
- **Projektarbeit:** Jeder Prozessbesuch erhält einen eigenen Git-Checkout. Der Worker führt Befehle direkt aus. Es gibt keinen zusätzlichen Container pro Job und keinen Docker-Socket im Worker. Git-Artefakte, Beratungen und private Codex-Konten liegen auf einem gemeinsamen dauerhaften Datenträger.
- **Versionen:** Die Installation legt unveränderliche Kopien des Fachcodes unter `.local/releases/<hash>` an. Windmill-Skripthashes verweisen auf diese Kopien. Neue Installationen verändern bereits gestartete Abläufe nicht.

Der gemeinsame Worker ist die gewählte Vertrauensgrenze. Einzelne Jobs haben getrennte Checkouts und bereinigte Umgebungsvariablen, aber keine eigene Betriebssystem-Isolation. Das ist für vertrauenswürdige Projekte gedacht; ein Shellprozess hat die Rechte seines Workers. Die Pfadprüfung schützt die übernommenen Git-Änderungen und ist keine Betriebssystem-Sicherheitsgrenze.

## Bedienung

### Mit Sprowi durchs Gelände

Auf der Startseite öffnet ein Klick auf Sprowi seine Sprechblase. **Rundgang**
führt zuerst zu offenen Fragen und Freigaben. Über **Weiter** besucht er
die nächste Halle. **Lauf öffnen** zeigt den zugehörigen Auftrag. Mit der Schließen-Schaltfläche beendest du den Rundgang. Bei
reduzierter Bewegung wechselt er direkt zur nächsten Halle.

Über **Sprowi fragen** oder die Taste `/` siehst du die Hallen nach
Dringlichkeit. Sprowi versteht lokale Befehle und nutzt die Statusdaten
des gesamten Boards. Du kannst zum Beispiel Folgendes eingeben.

- „Was braucht mich?“ zeigt offene Entscheidungen und gestoppte Läufe.
- „Zeig mir Kursplan“ führt direkt zur passenden Halle.
- „Schau mal in die Factory“ startet einen automatischen **Kontrollgang**.
  Sprowi besucht bis zu drei Hallen und meldet anschließend, wo du gefragt
  bist. **Anhalten** beendet den Kontrollgang an der aktuellen Halle.
- „Idee für Kursplan: Freie Plätze per Link vergeben“ bereitet die Übergabe
  an Kursplan vor. Unter **Eigene Idee** kannst du auch eine neue Factory
  als Ziel wählen.

Solange der Hub geöffnet ist, meldet Sprowi neue Rückfragen, Freigaben,
Stopps und Ergebnisse. Die Meldungen bleiben in diesem Tab. Die Auswahl
einer ausgeblendeten Halle hebt den Board-Filter auf. Sprowi genehmigt
keine Pläne und startet keine Aufträge von selbst.

Mit importierten Ideen öffnet **Ideen holen** die Ideenwerkstatt. Wähle
**Idee übernehmen**, dann eine verbundene Factory oder **Neue Factory**.
Eine neue Factory entsteht erst mit **Factory anlegen**. Du kannst ein
vorhandenes Repository wählen oder es später verbinden. Sprowi übernimmt
Titel und Dateipfad in den Auftragsentwurf. Ergänze die Details vor dem
Start. Entwürfe bleiben im offenen Tab und gehen beim Neuladen verloren.
Der Rundgang nutzt die vorhandenen Statusdaten und startet keine KI-Aufträge.

### Projekte verbinden

Unter **Konfiguration → Projektverzeichnis** lässt sich ein Git-Repository mit einer `projects.yaml` verbinden. Das Repository-Formular verwendet dieselben Felder für Git-Adresse, Branch und optionalen Zugriffstoken wie die einzelnen Factories. Es liest ausschließlich die Liste `projects` mit `name`, `repo` und optional `ref` (Standard `HEAD`); `tooling` wird nicht importiert. Auch ein lokales Git-Repository ist möglich; gelesen wird immer der committed Stand des ausgewählten Branches.

Die Projekte erscheinen automatisch auf dem Fabrikgelände. Solange die Startseite geöffnet ist, wird das Verzeichnis höchstens einmal pro Minute aktualisiert; **Projekte aktualisieren** lädt es sofort neu. Bestehende Factories werden anhand von Repository und Branch wiederverwendet, individuelle Namen, Konfigurationen und Läufe bleiben erhalten. Neue Factories haben ihre Git-Adresse bereits im Repository-Formular eingetragen und werden dort vor dem ersten Auftrag verbunden. Ein gespeicherter Verzeichnis-Token kann dabei nur für Projekt-Repositories auf demselben HTTPS-Host und Port übernommen werden. Tokens werden als verschlüsselte Windmill-Variablen gespeichert und nicht an die Oberfläche zurückgegeben. Ein leeres Tokenfeld behält den Zugang zum unveränderten Verzeichnis; die Checkbox entfernt ihn ausdrücklich.

Fehler beim Abruf oder ungültiges YAML lassen die letzte erfolgreiche Übersicht bestehen. Entfernte importierte Projekte verschwinden vom Gelände, ihre Factories und bisherigen Läufe bleiben in der Seitenleiste erreichbar. Bereits vorher manuell angelegte Factories bleiben auch auf dem Gelände sichtbar.

Repository verbinden, Modellzugang hinterlegen, Auftrag beschreiben und den geprüften Plan freigeben. Kommentarfenster, Enter zum Speichern, Shift+Enter für Zeilenumbrüche, Dateimarkierungen und kompakte Freigaben bleiben erhalten. Die Freigabe wird gegen den konkreten Plan-Digest geprüft. Ein veralteter Plan wird nicht freigegeben.

ChatGPT-Gerätecode-Anmeldungen laufen über die Codex CLI in einem eigenen Windmill-Job: Code vorbereiten, in die Zwischenablage kopieren und anschließend „Weiter zu OpenAI“. Warten, Statusabfragen und Abschluss funktionieren über getrennte Skriptaufrufe. Ein Abbruch beendet nur den zugehörigen Anmeldeprozess. Die tatsächliche Kontofreigabe erfolgt weiterhin bei OpenAI.

Prüfungen laufen mit den Werkzeugen des dauerhaften Workers. Ein fehlender Befehl oder ein erkanntes Ausführungsproblem wird als Umgebungsproblem behandelt und nicht durch wiederholte Code-Nacharbeit kaschiert. Die abschließende Übertragung des Ergebnisbranches bleibt eine ausdrückliche Bedienaktion; der Ausgangsbranch wird nicht überschrieben.

### Produktionslinie bearbeiten

Öffne im Designer **Linie bearbeiten**. Die Vorschau zeigt die Stationen und Übergänge
deiner Factory. Teile den Build in Backend und Frontend auf oder fordere eine zweite
Meinung an. Lege fest, wie oft eine Änderung zur Nacharbeit zurückgehen darf. Die
menschliche Freigabe, die Projektprüfungen und mindestens ein Code-Review bleiben
Pflicht. Erst nach der Übernahme gilt die Linie für neue Aufträge und neue Versuche.
Laufende Aufträge behalten ihre bisherige Linie.

In der Halle wählst du pro KI-Station unter **Auftrag & Modell** einen Modellzugang.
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
FACTORY_WORKER_MEMORY=8g
FACTORY_CONTROL_MEMORY=1g
```

Anschließend `docker compose --env-file .local/compose.env up -d worker control` ausführen. Änderungen können Worker neu starten; laufende Arbeit vorher abschließen. Die Standardwerte sind 4 GiB für vier Projekt-Workerprozesse gemeinsam und 1 GiB für zwei Bedien-Workerprozesse gemeinsam. Es gibt keine RAM- oder tmpfs-Limits pro Factory-Job. Beim lokalen Start gelten die Ressourcen der Host-Instanz.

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

Die abgeschlossene lokale Migration hat **1 Projekt, 2 Factories, 7 Läufe und 65 Prozessbesuche** übernommen. Historische Läufe werden nicht automatisch neu gestartet. Der wartende Lauf `86966163c39a` ist mit ursprünglichem Status archiviert; er kann über „Erneut versuchen“ einen neuen Windmill-Lauf mit neuer Planfreigabe erhalten. Git-Spiegel, Artefakte und Kontodaten blieben an ihren bisherigen Orten.

Das Datenbankabbild und der vorige Stand liegen lokal unter `.local/before-native-windmill/`; der ausgebaute Backend-Code und seine alten Tests unter `.local/retired-factory-backend/`. Diese Verzeichnisse enthalten private Daten und gehören nicht in ein öffentliches Repository. Die alte SQLite-Datei wird von der neuen Laufzeit nicht mehr benutzt.

## Prüfen

```sh
.venv/bin/python -m pytest -q
.venv/bin/ruff check windmill_factory tests/native
npm run test:browser
```

Für den Rundgang und beide Ideenübergaben genügt mit installierten
Entwicklungsabhängigkeiten und Chromium auch `node tests/sprowi-browser.cjs`.
Dieser Browsertest verwendet lokale Antworten an der Windmill-Schnittstelle.

Die Integrationstests benötigen die laufende lokale Windmill-Instanz. Sie verwenden ausschließlich den separaten Workspace `factory-native-test`, temporäre Git-Repositories und lokale Modell-/Codex-Testgegenstellen. Sie testen echte native Jobs und Flows: Planung, Freigabe, veraltete Entscheidungen, Rückfragen, Planrevision, Nacharbeit, Schleifenlimit, Abbruch, unerlaubte Schreibpfade, Gerätecode-Anmeldung und die Browseranbindung. Es entstehen keine bezahlten Modellaufrufe.

Bei einem separat installierten Browser `CHROMIUM_PATH` setzen. Die Kommentar-/Status-Browsertests verwenden kontrollierte Fachdaten über die echte native API-Anbindung der Oberfläche.
