# Portfolio im Factory Hub

Der Import übernimmt jedes Projekt aus `projects.yaml → projects` als Fabrik
mit einer **Portfoliolinie**. Ist genau eine vorhandene Fabrik mit einem
gleichnamigen Projekt verbunden, erscheint sie auf dem Board nur einmal.
Bei aktivierter Recherche zeigt ihre Übersicht **Standardlinie** und
**Ideenentwicklung** gemeinsam. **Auftrag prüfen** öffnet die bisherige
Portfoliolinie für das Planreview. Bei deaktivierter Recherche bleibt
die Planprüfung direkt als Linie sichtbar.
Bei einer mehrdeutigen Zuordnung bleiben die Fabriken getrennt.

| Bestandteil | Quelle und Aufgabe |
|---|---|
| Portfolio | Die **Ideenwerkstatt** zeigt Vorschläge aus `ideas/NNN-*.md`. **Ideenlinie ansehen** öffnet den Ablauf `discovery` des Portfolios. |
| Idee | Eine Idee kann Input für ein Startup, der Keim eines neuen Startups oder noch offen sein. Im optionalen Markdown-Abschnitt `## Ziel` steht dafür der registrierte Projektname oder `new-startup`. Vorschläge ohne Zuordnung bleiben im Portfolio. Ein Owner entscheidet über die Auswahl. |
| Portfoliolinie | Die Fabrik zeigt `workflows.feature` aus der `factory.yaml` des jeweiligen Startups. Ohne eigene Datei gilt die Vorgabe des Portfolios. Bedingungen und Übergänge stehen unter `on`. |
| Startup-Schnittstelle | `startup-interface.yaml` bindet benannte Aktionen an Befehle und Ressourcen an Dateien im Startup-Repo. Die Vorprüfung liest sie aus dem gepinnten Git-Commit. Projektmetadaten einer vorhandenen `startup.yaml` können dort bleiben. |
| Ausführung | Windmill führt die Eingangsstation aus und übergibt einen erfolgreichen Auftrag am Ausgang zu `sprowi.plan-review` an den lokalen Sprowi-Worker. Ein Job hält Commit, Playbook- und Auftragshash sowie die nächste Station fest. |
| Weitere Stationen | Der Entwurf sieht Sprowi für Ideenvorschläge, Planung, Umsetzung und Review vor. Projektcode und Checks sollen in separaten, kurzlebigen Sandboxes laufen. Das Planreview läuft in einer Sprowi-Sandbox. Umsetzung und Veröffentlichung nach Freigabe sind für diesen Importpfad noch offen. |

## Lokal ausprobieren

Starte den Factory Hub mit `python3 scripts/start-compose.py`. Die folgenden Befehle laufen im Runner-Repository mit installiertem `requirements.txt`. `HUB` bezeichnet den lokalen Portfolio-Checkout mit `projects.yaml`, `ideas/` und `projects/startups/<name>/`.

```sh
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" import
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" run \
  --project "$STARTUP" --ref "$REVISION" --brief "$BRIEF"
```

Der Default ist `$HUB/factory.yaml` im Format des [Template-Vorschlags](https://github.com/Deploy-your-Startup/startup-factory-template/pull/66). Liegt das Playbook noch in einem separaten Template-Checkout, vor `import` oder `run` die Option `--playbook /pfad/zur/factory.yaml` angeben. Für einen abgetrennten Startup-Checkout kann `run --repo /pfad/zum/worktree` verwenden. Der Import zeigt den lokalen Entwurf, der Lauf liest die Produktionslinie und Schnittstelle des Startups aus `--ref`. Private Projektdaten, Ergebnisdateien und Token gehören ins ignorierte Compose-Datenverzeichnis.

## Im Factory Hub navigieren

Alle Fabriken stehen unabhängig voneinander auf einem Board. Ein erneuter
Import übernimmt Änderungen am Projektverzeichnis, an den Ideen und an den
Portfoliolinien.

- Ziehe eine Fabrik an ihren neuen Platz. Escape bricht das Ziehen ab.
  Die Anordnung bleibt in diesem Browser unter derselben Adresse gespeichert.
  Aufträge und Produktionslinien bleiben unverändert.
- Ziehe die freie Fläche oder halte beim Ziehen die Leertaste gedrückt, um den
  Ausschnitt zu verschieben. Das Mausrad zoomt zum Zeiger. Auf dem Touchscreen
  kannst du zwei Finger auseinanderziehen. Beim Hineinzoomen erscheinen bis
  zu drei Stationsnamen pro Fabrik.
- **Alle einpassen** zeigt alle Fabriken und löscht Such- und Statusfilter.
  **Anordnung zurücksetzen** stellt die ursprünglichen Plätze wieder her.
  Du kannst diese Aktion direkt rückgängig machen.
- In **Fabrik finden** fokussiert die Eingabetaste den ersten Treffer.
  Drücke sie erneut, um ihn zu öffnen. **Liste** zeigt auch lange Namen
  und Aufträge. Auf dem Board verschieben Pfeiltasten den Ausschnitt und
  Umschalt + Pfeiltasten die fokussierte Fabrik. Mit + und − zoomst du,
  mit 0 passt du alle Fabriken ein.

### Produktionslinien und Läufe einer Fabrik

Bei mehreren Läufen öffnet der Klick auf die Fabrik ihre Übersicht.
Das gilt auch für die Liste und **Läufe ansehen** bei Sprowi. Bei einem
einzelnen aktuellen Lauf gelangst du direkt zum Auftrag oder Bericht.
Wenn beide Linien verfügbar sind, öffnet sich vor dem ersten Lauf die
Linienauswahl. Sprowi bietet dafür **Produktionslinien ansehen** an.
Im Designer, im Auftrag und auf der Portfoliolinie führt **Zur Fabrik**
zur Übersicht. **Alle Fabriken** bringt dich zurück zum Factory Hub.

Pro verfügbarer Produktionslinie siehst du die Zahl der Stationen und
offenen Läufe. **Standardlinie** öffnet den [Designer](station-contracts.md),
**Neuer Auftrag** das zugehörige Formular. **Ideenentwicklung** zeigt die Rechercheläufe
dieses Startups. **Auftrag prüfen** öffnet das importierte Feature-Playbook. Wähle eine Station und öffne **Liniendetails**, um
ihre möglichen Übergänge zu sehen.

| Gruppe | Welche Läufe erscheinen hier? |
| --- | --- |
| **Du bist dran** | Offene Rückfragen und ausstehende Freigaben |
| **In Arbeit** | Laufende Aufträge und Jobs in der Warteschlange |
| **Verlauf** | Ergebnisse, gestoppte Läufe und frühere Versuche |

Bei mehreren Versuchen eines Auftrags auf der Standardlinie zählt nur der
neueste als offen. Jeder Versuch bleibt einzeln erreichbar. Ein Portfoliolauf,
der zugleich im Verlauf und als aktueller Lauf vorliegt, erscheint einmal.
Wenn die Fabrik beide Linien hat, nennt jeder Eintrag die zugehörige Linie.
Eine Fabrik mit einer offenen Frage und einem parallel laufenden Auftrag
findest du unter **Du bist dran** und unter **Arbeitet**.

### Adressen und Browsernavigation

| Ziel | Adresse |
| --- | --- |
| Fabrik mit Standardlinie | `?fabrik=<ID>&view=runs` |
| Fabrik nur mit Portfoliolinie | `?fabrik=<Projektname>&linie=portfolio&view=runs` |
| Designer der Standardlinie | `?fabrik=<ID>&view=design` |
| Ideenentwicklung im Startup | `?fabrik=<Projektname>&linie=ideen` |
| Portfoliolinie | `?fabrik=<Projektname>&linie=portfolio` |
| Lauf der Standardlinie | `?run=<Lauf-ID>` |
| Bericht der Portfoliolinie | `?lauf=<Job-ID>` |

Kopiere die Adresse aus dem Browser, um das Ziel nach der Anmeldung wieder
zu öffnen. Ältere Lesezeichen werden beim Öffnen umgeschrieben. Wenn du aus
der Fabrikübersicht einen Lauf öffnest, führt **Zurück** zuerst zum gewählten
Eintrag und beim nächsten Schritt zum vorherigen Board-Ausschnitt mit Suche,
Filter und Fokus. Zoomen erzeugt keine zusätzlichen Verlaufseinträge.

## Umfang der Portfoliolinie

Der Eingang muss `feature.prepare` mit einem `ready`- und einem `failed`-Ausgang sein. Ein echter Windmill-Worker prüft Auftrag, Schnittstellen-Version, vorhandene Test-Richtlinie und deklarierte Checks. Die native Verzweigung wählt das im Playbook angegebene Ziel. Der CLI-Exitcode ist 0 für eine erfolgreiche Vorprüfung und 2 für fachliche Befunde. Die Dateien unter `.local/compose/portfolio-runs/` enthalten je Job das Ergebnis. Die Portfoliolinie zeigt die letzte Vorprüfung für ein passendes Playbook.

Beim Kartenalbum-Vergleich fehlte am Basis-Commit von PR #99 die Schnittstelle. Der erste Job nahm den Ausgang zu `stop`. Ein lokaler Testcommit auf derselben Basis ergänzte die Test-Richtlinie und drei bestehende mise-Checks. Mit demselben Auftrag und Playbook erreichte der zweite Job den Ausgang zu `plan-review`. Dieser frühere CLI-Vergleich endete an der Übergabe. Auf der Portfoliolinie führt Windmill inzwischen auch das Modellreview aus und zeichnet den Übergang zur nächsten Station auf. Offene Entscheidungen für Justin und Philipp sind die Modell- und Budgetbindung pro Station und die Übergabe von Sandbox-Nachweisen an Windmill.

## Prüfen

```sh
.venv/bin/python -m pytest -q
node tests/board-browser.cjs
node tests/factory-runs-browser.cjs
node tests/native/portfolio-browser.cjs
```

Der Board-Test prüft Platzieren, Zoom, Suche, Liste und Verlauf mit 10 und
50 Fabriken. Der zweite Browsertest deckt parallele Aufträge, frühere Versuche
und die Auswahl bei verknüpften Produktionslinien ab. Der letzte Test erwartet
einen laufenden lokalen Factory Hub mit importiertem Portfolio. Er öffnet die
Ideenliste, die Ideenlinie und die importierten Fabriken über die angemeldete
Oberfläche. `tests/status-browser.cjs` und `tests/registry-browser.cjs` prüfen
Live-Status, Berichte und Projektwechsel mit kontrollierten Daten.

## Einen Auftrag auf der Portfoliolinie starten

Starte den Hub mit `scripts/start-compose.py --portfolio "$HUB"`. Der lokale
Sprowi-Worker nimmt dann auch direkte Aufträge über den Windmill-Zugang des
Hubs an. Ein bereits laufender älterer Worker muss nach Abschluss seiner Jobs
neu gestartet werden. Beim manuellen Worker-Start schaltet `--line-orders`
diese Funktion frei. Nur vertrauenswürdigen Personen Zugang geben. Starts
können Modellkosten verursachen.

- **Portfoliolinie → Neuer Auftrag** öffnet Titel und Beschreibung. Mit
  **Auftrag starten** prüft die Linie den letzten Commit im sauberen lokalen
  Checkout des registrierten Projekts. Das importierte Playbook muss passen.
  Je nach Übergang folgt das Planreview. Für die Umsetzung wechsle zur Standardlinie.
- **Ideenlinie ansehen → Neuer Auftrag** startet nach **Auftrag starten** eine
  neue Recherche. Projektfokus und Recherchewunsch sind optional. Sprowi
  recherchiert mit den eingerichteten Quellen, bewertet die Vorschläge und
  erfasst geprüfte Ideen unter `ideas/` in einem lokalen Git-Commit. Über
  **Ideen ansehen** öffnest du die Ideenwerkstatt. Browseraufträge pushen
  auch bei aktivierter CLI-Veröffentlichung keine Ideen.

### Auftrag alternativ per CLI vorbereiten

Lege einen Auftrag mit seinem Git-Stand im lokalen Factory Hub ab.

```sh
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" stage \
  --project "$STARTUP" --ref "$REVISION" --brief "$BRIEF" --title "$TITLE"
```

Öffne die **Portfoliolinie**. Sie zeigt den vorbereiteten Auftrag.
Unter **Liniendetails** findest du den Commit und nach dem Start die Job-ID.
**Lauf starten** startet den Windmill-Job an der Eingangsstation des Playbooks.
Die Portfoliolinie zeigt den erreichten Übergang, bei fehlendem Sprowi-Adapter
den blockierten Planreview. Eine ausgewählte KI-Station zeigt Engine und Modell
aus dem importierten Playbook. Ein laufender Job bleibt beim Schließen und
Wiederöffnen sichtbar. Ein geändertes Playbook erfordert ein erneutes
Vorbereiten des Auftrags.

Bei einer eindeutig verknüpften Fabrik öffnet **Neuer Auftrag auf der
Standardlinie** das Formular für einen eigenen Auftrag. Für den Start
benötigst du einen verbundenen Modellanbieter. Unter **Liniendetails**
öffnet **Standardlinie gestalten** den Designer.

### Sprowi für das Planreview verbinden

Verbinde beim Start den lokalen Portfolio-Checkout mit Sprowi. Er benötigt
Docker Sandboxes, das konfigurierte Modellkonto und für
jedes Startup einen sauberen Checkout unter `projects/startups/<name>` am
vorbereiteten Commit. Die Produktionslinie und der Auftrag stammen aus dem
ausgewählten Startup. Die Verbindung gilt für alle importierten Fabriken.

```sh
python3 scripts/start-compose.py --portfolio "$HUB"
```

Der Start speichert die Auswahl privat unter `.local/`. Für eine Installation mit einem anderen Modellkonto lassen sich `--review-engine` und `--review-model` beim Start festlegen. Die Zugangsdaten bleiben auf dem Host. Siehe [Migration](sprowi.md). Während eines laufenden Reviews bleibt der Host-Worker aktiv.

**Lauf starten** legt einen Windmill-Flow an. Nach der Eingangsprüfung fordert dieser genau das Planreview an. Sprowi liest den gepinnten Auftrag und nutzt seine Agent-Sandbox. Windmill wartet auf das Urteil, folgt dem im Playbook benannten Ausgang und speichert das Ergebnis unter derselben Job-ID. Bei fehlender Verbindung oder ungültigem Urteil sieht der Owner den Fehler im Lauf.

**Aktuellen Lauf ansehen** öffnet die Auswertung. Der Link funktioniert auch nach einem Neuladen. **Letzte Läufe** enthält bis zu zehn Einträge pro Projekt. Die Auswertung zeigt das tatsächlich verwendete Modell, die Review-Dauer, offene Punkte und verfügbare Tokenmessungen. Bei Codex sind Cache-Lesezugriffe in den Eingabetokens enthalten. Die Gesamtsumme zählt Eingabe und Ausgabe jeweils einmal. Fehlende Messwerte erscheinen als „Nicht gemeldet“.

Ein aktiver Windmill-Lauf beleuchtet die Fabrik und bewegt ihr Förderband. Bei einer Übergabe an einen Menschen zeigt die Fabrik „Freigabe nötig“. Öffne im Bericht eine ausgeführte Station. Unter **In** liest du ihre Eingabedaten, unter **Out** ihr gespeichertes Ergebnis. Der Bericht übernimmt die Daten der Windmill-Jobs. Bei älteren Läufen ohne abrufbare Stationsdaten bleibt die gespeicherte Zusammenfassung sichtbar.

### Lokaler Direktzugang

Für einen persönlichen Test auf dem eigenen Rechner kann der UI-Container den eingeschränkten Zugangsschlüssel für die Oberfläche verwenden. Dazu die UI an `127.0.0.1:8787` binden, die Datei mit dem UI-Schlüssel für den Prozess lesbar und schreibgeschützt einhängen und `FACTORY_LOCAL_UI_KEY_FILE` auf diesen Containerpfad setzen. Der Browser öffnet den Factory Hub dann direkt. Die Freischaltung gilt für lokale Browser auf diesem Rechner. Die Einstellung und die Schlüsseldatei gehören zur privaten Installation. Entfernt man die Einstellung und erstellt den UI-Container neu, erscheint wieder die Anmeldung.

### Registrierung beim Onboarding

Der Installer kann ein bestehendes Portfolio mit dieser Installation verbinden.
Für jedes Startup übernimmt die App die GitHub-Adresse aus `projects.yaml`,
klont das Repository und verknüpft es mit einer Fabrik in der Seitenleiste.
Erneutes Onboarding verwendet bestehende Verbindungen. Bei widersprüchlichen
Namen oder Adressen fordert die App eine Klärung an.

Wer GitHub-Zugriff einrichtet, wählt im Browser die betroffenen Repositories
des jeweiligen Owners und gewährt lesenden Zugriff auf die Inhalte. Der Token
wird verdeckt eingegeben und als Windmill-Secret gespeichert. Ein bereits
passender Token kann dem Prozess über `FACTORY_GITHUB_TOKEN` bereitgestellt
werden. Die Modellauswahl öffnet sich beim ersten Start in der Oberfläche.
Die Auswahl umfasst Claude mit Anthropic-API-Schlüssel, OpenAI, OpenRouter, Ollama und eigene kompatible Endpunkte. Für ein ChatGPT-Abo erfolgt die Anmeldung über den Gerätecode des Codex-Clients.

Die Abnahmekriterien für verbundene Startups stehen in [ADR 0001](adr/0001-portfolio-onboarding.md). Für lokale Tests unterstützt `scripts/onboard-portfolio.py` die Optionen `--local-checkouts` und `--port`.
