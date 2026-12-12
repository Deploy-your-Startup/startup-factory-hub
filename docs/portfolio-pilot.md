# Portfolio und Produktionsstrecken

Der Pilot ist für eine selbst betriebene Factory eines Owners gedacht. Die Startseite übernimmt eine Halle pro Eintrag aus `projects.yaml → projects`. Ein Import aktualisiert diese Ansicht. Ein eindeutig verbundenes, gleichnamiges Projekt lässt sich aus derselben Halle auf der Standardstrecke starten. Weitere ausführbare Factories behalten ihre Kachel.

| Bestandteil | Quelle und Aufgabe |
|---|---|
| Portfolio | Der Hub registriert Startups in `projects.yaml`. Die Ideenwerkstatt zeigt die `discovery`-Strecke des Hubs und Vorschläge aus `ideas/NNN-*.md`. |
| Idee | Eine Idee kann Input für ein Startup, der Keim eines neuen Startups oder noch offen sein. Im optionalen Markdown-Abschnitt `## Ziel` steht dafür der registrierte Projektname oder `new-startup`. Vorschläge ohne Zuordnung bleiben im Portfolio. Ein Owner entscheidet über die Auswahl. |
| Produktionsstrecke | Die Halle zeigt `workflows.feature` aus der `factory.yaml` des jeweiligen Startups. Ohne eigene Datei gilt die Portfolio-Strecke. Bedingungen und Übergänge stehen unter `on`. |
| Startup-Schnittstelle | `startup-interface.yaml` bindet benannte Aktionen an Befehle und Ressourcen an Dateien im Startup-Repo. Die Vorprüfung liest sie aus dem gepinnten Git-Commit. Projektmetadaten einer vorhandenen `startup.yaml` können dort bleiben. |
| Ausführung | Windmill führt die Eingangsstation aus und übergibt einen erfolgreichen Auftrag am Ausgang zu `sprowi.plan-review` an den lokalen Sprowi-Worker. Ein Job hält Commit, Playbook- und Auftragshash sowie die nächste Station fest. |
| Weitere Stationen | Der Entwurf sieht Sprowi für Ideenvorschläge, Planung, Umsetzung und Review vor. Projektcode und Checks sollen in separaten, kurzlebigen Sandboxes laufen. Das Planreview läuft in einer Sprowi-Sandbox. Umsetzung und Veröffentlichung nach Freigabe sind für diesen Importpfad noch offen. |

## Lokal ausprobieren

Starte die Factory mit `python3 scripts/start-compose.py`. Die folgenden Befehle laufen im Runner-Repository mit installiertem `requirements.txt`. `HUB` bezeichnet den lokalen Portfolio-Checkout mit `projects.yaml`, `ideas/` und `projects/startups/<name>/`.

```sh
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" import
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" run \
  --project "$STARTUP" --ref "$REVISION" --brief "$BRIEF"
```

Der Default ist `$HUB/factory.yaml` im Format des [Template-Vorschlags](https://github.com/Deploy-your-Startup/startup-factory-template/pull/66). Liegt das Playbook noch in einem separaten Template-Checkout, vor `import` oder `run` die Option `--playbook /pfad/zur/factory.yaml` angeben. Für einen abgetrennten Startup-Checkout kann `run --repo /pfad/zum/worktree` verwenden. Der Import zeigt den lokalen Entwurf, der Lauf liest die Produktionsstrecke und Schnittstelle des Startups aus `--ref`. Private Projektdaten, Ergebnisdateien und Token gehören ins ignorierte Compose-Datenverzeichnis.

## Auf dem Fabrikgelände

Alle Hallen stehen auf einem gemeinsamen Board. Jede hat ihre eigene Produktionsstrecke. Eine mit dem Portfolio verknüpfte Factory erscheint einmal. Die Ideenwerkstatt bleibt über dem Gelände erreichbar. Ein erneuter Import übernimmt Änderungen an der Registry, den Ideen und den Strecken.

- Ziehe eine Halle an ihren neuen Platz. Escape bricht das Ziehen ab. Die Anordnung bleibt in diesem Browser unter derselben Adresse gespeichert. Sie ändert keine Aufträge oder Produktionsstrecken.
- Ziehe die freie Fläche oder halte beim Ziehen die Leertaste gedrückt, um den Ausschnitt zu verschieben. Das Mausrad zoomt zum Zeiger. Auf dem Touchscreen kannst du zwei Finger auseinanderziehen. Beim Hineinzoomen erscheinen bis zu drei Stationsnamen pro Halle.
- **Alle einpassen** zeigt wieder das ganze Gelände und löscht Such- und Statusfilter. **Anordnung zurücksetzen** stellt die ursprünglichen Plätze wieder her. Du kannst diese Aktion direkt rückgängig machen.
- In **Factory finden** fokussiert die Eingabetaste den ersten Treffer. Eine weitere Eingabe öffnet ihn. **Liste** zeigt auch lange Namen und Aufträge. Auf dem Board verschieben Pfeiltasten den Ausschnitt und Umschalt + Pfeiltasten die fokussierte Halle. Mit + und − zoomst du, mit 0 passt du alle Hallen ein.

Öffne eine importierte Halle und wähle **Streckendetails**, um mögliche Ausgänge einer Station zu sehen. Bei laufender Arbeit oder vorliegenden Ergebnissen führt der Link direkt zum zugehörigen Lauf oder Bericht. Die Browsernavigation bewahrt Suche, Ausschnitt und Fokus. Die Adresse der Halle, des Designers, des Auftrags oder des Berichts lässt sich nach einer Anmeldung erneut öffnen.

Die Browserprüfungen in `tests/board-browser.cjs` decken Platzieren, Zoom, Suche, Liste und Verlauf mit 10 und 50 Hallen ab. `tests/status-browser.cjs` und `tests/registry-browser.cjs` prüfen Live-Status, Berichte und Projektwechsel mit kontrollierten Daten. `tests/native/portfolio-browser.cjs` prüft den Importbestand einer laufenden Instanz.

## Umfang des Durchstichs

Der Eingang muss `feature.prepare` mit einem `ready`- und einem `failed`-Ausgang sein. Ein echter Windmill-Worker prüft Auftrag, Schnittstellen-Version, vorhandene Test-Richtlinie und deklarierte Checks. Die native Verzweigung wählt das im Playbook angegebene Ziel. Der CLI-Exitcode ist 0 für eine erfolgreiche Vorprüfung und 2 für fachliche Befunde. Die Dateien unter `.local/compose/portfolio-runs/` enthalten je Job das Ergebnis. Die Halle zeigt die letzte Vorprüfung für ein passendes Playbook.

Beim Kartenalbum-Vergleich fehlte am Basis-Commit von PR #99 die Schnittstelle. Der erste Job nahm den Ausgang zu `stop`. Ein lokaler Testcommit auf derselben Basis ergänzte die Test-Richtlinie und drei bestehende mise-Checks. Mit demselben Auftrag und Playbook erreichte der zweite Job den Ausgang zu `plan-review`. Dieser frühere CLI-Vergleich endete an der Übergabe. Über die Halle führt Windmill inzwischen auch das Modellreview aus und zeichnet den Übergang zur nächsten Station auf. Offene Entscheidungen für Justin und Philipp sind die Modell- und Budgetbindung pro Station und die Übergabe von Sandbox-Nachweisen an Windmill.

## Prüfen

```sh
.venv/bin/python -m pytest -q
node tests/native/portfolio-browser.cjs
```

Der Browsertest erwartet eine laufende lokale Factory mit importiertem Portfolio. Er öffnet die Ideenliste, die Discovery-Strecke und jede importierte Halle über die authentifizierte Oberfläche.

### Einen Auftrag in der Halle starten

Der Owner kann einen Auftrag mit seinem Git-Stand in der lokalen Factory hinterlegen. Er ist danach bei jedem Öffnen der Halle verfügbar.

```sh
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" stage \
  --project "$STARTUP" --ref "$REVISION" --brief "$BRIEF" --title "$TITLE"
```

Die Halle zeigt den Auftragstitel. Der Commit steht unter **Streckendetails**. **Factory-Lauf starten** startet den Windmill-Job an der Eingangsstation des Playbooks. Die Halle zeigt den erreichten Übergang, bei fehlendem Sprowi-Adapter den blockierten Planreview. Unter **Streckendetails** steht die Job-ID. Eine ausgewählte KI-Station zeigt Engine und Modell aus dem importierten Playbook. Ein laufender Job bleibt beim Schließen und Wiederöffnen sichtbar. Ein geändertes Playbook erfordert ein erneutes Vorbereiten des Auftrags. **Neuer Auftrag auf der Standardstrecke** öffnet das vorhandene Auftragsformular, wenn genau eine Factory über ein gleichnamiges Projekt verbunden ist. Dieses Formular startet den bestehenden Modellablauf mit Planreview und Freigabe und benötigt einen verbundenen Modellanbieter.

### Sprowi an die Factory anschließen

Ein Owner verbindet den lokalen Sprowi-Hub beim Start. Der Hub benötigt die Factory-Planreview-Module, Docker Sandboxes, das konfigurierte Modellkonto und für jedes Startup einen sauberen Checkout unter `projects/startups/<name>` am vorbereiteten Commit. Die Produktionsstrecke und der Auftrag stammen aus dem ausgewählten Startup. Die Verbindung gilt für alle registrierten Hallen.

```sh
python3 scripts/start-compose.py --sprowi-hub "$HUB"
```

Der Start speichert die Auswahl privat unter `.local/`. Für eine Installation mit einem anderen Modellkonto lassen sich `--review-engine` und `--review-model` beim Start festlegen. Zugangsdaten verwaltet der vorhandene Sprowi-Hub. Während eines laufenden Reviews bleibt der Host-Worker aktiv.

**Factory-Lauf starten** legt einen Windmill-Flow an. Nach der Eingangsprüfung fordert dieser genau das Planreview an. Sprowi liest den gepinnten Auftrag und nutzt seine Agent-Sandbox. Windmill wartet auf das Urteil, folgt dem im Playbook benannten Ausgang und speichert das Ergebnis unter derselben Job-ID. Bei fehlender Verbindung oder ungültigem Urteil sieht der Owner den Fehler im Lauf.

**Aktuellen Lauf ansehen** öffnet die Auswertung. Der Link funktioniert auch nach einem Neuladen. **Letzte Läufe** enthält bis zu zehn Einträge pro Projekt. Die Auswertung zeigt das tatsächlich verwendete Modell, die Review-Dauer, offene Punkte und verfügbare Tokenmessungen. Bei Codex sind Cache-Lesezugriffe in den Eingabetokens enthalten. Die Gesamtsumme zählt Eingabe und Ausgabe jeweils einmal. Fehlende Messwerte erscheinen als „Nicht gemeldet“.

Auf dem **Fabrikgelände** öffnet der Status neben dem Auftragsnamen direkt den Laufbericht. Ein aktiver Windmill-Lauf beleuchtet die Halle und bewegt ihr Förderband. Bei einer Übergabe an einen Menschen zeigt die Halle „Freigabe nötig“. Öffne im Bericht eine ausgeführte Station. Unter **In** liest du ihre Eingabedaten, unter **Out** ihr gespeichertes Ergebnis. Der Bericht übernimmt die Daten der Windmill-Jobs. Bei älteren Läufen ohne abrufbare Stationsdaten bleibt die gespeicherte Zusammenfassung sichtbar.

### Lokaler Direktzugang

Für einen persönlichen Test auf dem eigenen Rechner kann der UI-Container den eingeschränkten Factory-Zugangsschlüssel für die Oberfläche verwenden. Dazu die UI an `127.0.0.1:8787` binden, die Datei mit dem UI-Schlüssel für den Prozess lesbar und schreibgeschützt einhängen und `FACTORY_LOCAL_UI_KEY_FILE` auf diesen Containerpfad setzen. Der Browser öffnet die Factory dann direkt. Die Freischaltung gilt für lokale Browser auf diesem Rechner. Die Einstellung und die Schlüsseldatei gehören zur privaten Installation. Entfernt man die Einstellung und erstellt den UI-Container neu, erscheint wieder die Anmeldung.

### Registrierung beim Onboarding

Der Installer kann ein bestehendes Portfolio mit dieser Installation verbinden.
Für jedes Startup übernimmt die App die GitHub-Adresse aus `projects.yaml`,
klont das Repository und verknüpft es mit einer Factory in der Seitenleiste.
Erneutes Onboarding verwendet bestehende Verbindungen. Bei widersprüchlichen
Namen oder Adressen fordert die App eine Klärung an.

Wer GitHub-Zugriff einrichtet, wählt im Browser die betroffenen Repositories
des jeweiligen Owners und gewährt lesenden Zugriff auf die Inhalte. Der Token
wird verdeckt eingegeben und als Windmill-Secret gespeichert. Ein bereits
passender Token kann dem Prozess über `FACTORY_GITHUB_TOKEN` bereitgestellt
werden. Die Modellauswahl öffnet sich beim ersten Start in der Oberfläche.
Die Auswahl umfasst Claude mit Anthropic-API-Schlüssel, OpenAI, OpenRouter, Ollama und eigene kompatible Endpunkte. Für ein ChatGPT-Abo erfolgt die Anmeldung über den Gerätecode des Codex-Clients.

Die Abnahmekriterien für verbundene Startups stehen in [ADR 0001](adr/0001-portfolio-onboarding.md). Für lokale Tests unterstützt `scripts/onboard-portfolio.py` die Optionen `--local-checkouts` und `--port`.
