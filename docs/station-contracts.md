# Stationen und Projektfunktionen

Diese Anleitung beschreibt die **Standardlinie** einer Fabrik. Windmill
führt die für den jeweiligen Auftrag gespeicherte Produktionslinie aus.
Sie wählt Aktionen über IDs. Jedes Startup legt die dazugehörigen Programme
und Argumente in `startup-interface.yaml` fest. Ein Projekt ohne Schnittstelle
bleibt im Factory Hub sichtbar. Der erste Auftrag erfordert einen gültigen Vertrag.

## Die Standardlinie einer Fabrik bearbeiten

Bei mehreren Läufen führt ein Klick im Factory Hub zur Fabrikübersicht.
Im Auftrag erreichst du sie über **Zur Fabrik**. Wähle **Standardlinie**
und im Designer **Linie bearbeiten**. Bei einem eindeutig zugeordneten
Portfolioimport kann die Fabrik zusätzlich eine
[Portfoliolinie](portfolio-pilot.md) für direkte oder vorbereitete Aufträge anzeigen.
Sie verwendet das importierte Playbook.

Die Vorschau löst die Projektfunktionen auf, ohne einen Modellaufruf oder
einen Auftrag zu starten. Mit **Linie übernehmen** speicherst du Änderungen
für neue Aufträge und Versuche auf der Standardlinie dieser Fabrik.

Für ein versioniertes Beispiel ergänze die Optionen in der
`factory.yaml` des Portfolios oder des Startups.

```yaml
version: 1
extends: hub
workflows:
  feature:
    line:
      plan_review: true
      split_build: true
      review: true
      second_review: true
    limits: {rework: 1}
    stations:
      implement:
        instructions: Implementiere die API und die zugehörigen Tests.
      frontend:
        instructions: Verwende die fertige API und prüfe das Formular im Browser.
      second_review:
        instructions: Prüfe insbesondere Fehlerfälle und Zugänglichkeit.
```

- `plan_review` schaltet die Planprüfung vor der menschlichen Freigabe um.
  Die Freigabe bleibt in jeder Linie obligatorisch.
- `split_build` teilt die Umsetzung in zwei aufeinanderfolgende Jobs.
  `implement` übernimmt das Backend. `frontend` arbeitet auf dessen Stand weiter.
  Beide verwenden die freigegebenen Schreibpfade des Projekts. Getrennte
  Anweisungen legen ihre Aufgaben fest.
- `review` und `second_review` wählen die Code-Reviews. Mindestens eines
  muss aktiv bleiben. Jedes erhält die erfolgreichen Prüfungen der aktuellen
  Runde. Die zweite Meinung schaut unabhängig auf den geprüften Stand.
  Du kannst im Designer für jeden Job ein eigenes Modell wählen.
- `limits.rework: 1` erlaubt nach dem ersten Versuch eine weitere Runde.
  Bei Befunden beginnt die Umsetzung erneut. Alle Prüfungen und aktiven
  Reviews müssen am neuen Stand bestehen. Mit `0` endet der Auftrag beim
  ersten Befund. Ein Ergebnisbranch erfordert eine lückenlose erfolgreiche
  Prüfung und alle ausgewählten Reviews.

### Stations-IDs wählen

Im Playbook kann eine Station eine eigene ID und eine eigene Bezeichnung haben.
`role` ordnet ihr die Aufgabe aus der Feature-Vorlage zu. Vorhandene Playbooks
mit den bisherigen IDs brauchen keine `role`-Angabe.

```yaml
version: 1
extends: hub
workflows:
  feature:
    stations:
      owner_confirmation: {role: approval, label: Arbeitsauftrag bestätigen}
      regression_audit: {role: verify, label: Regression prüfen}
```

Verweise auf `approval` und `verify` in derselben Linie werden auf die gewählten
IDs aufgelöst. Die Freigabe und die abschließende Prüfung behalten ihre Aufgaben.
Eine durch das Projekt zugewiesene zusätzliche Prüfaktion bleibt beim Bearbeiten
im Hub erforderlich. `inherit_checks: true` in einer gespeicherten Hub-Station
übernimmt die Aktionen vom gewählten Projektstand. Neue IDs und Einstellungen
gelten ab dem nächsten Versuch.

Die Standardlinie verwendet Planreview, einen gemeinsamen Build und ein
Code-Review. Die vier Optionen wählen unterstützte Windmill-Schritte aus.
Eigene ausführbare Stationstypen, beliebige Übergänge und ein in Dollar
abgerechnetes Modellbudget gehören aktuell nicht zu diesen Optionen. Für die
Laufzeit stehen Zeit-, Modellaufruf- und Rundenlimits zur Verfügung.

## Im Startup

Ein minimales Beispiel benötigt nur ein ausführbares Testskript.

```yaml
version: 1
actions:
  checks.test: {argv: [./test]}
```

Eine ausführlichere Schnittstelle kann weitere Funktionen anbieten.

```yaml
version: 1
resources:
  testing.review-policy: {path: docs/testing.md}
actions:
  setup.local: {argv: [./scripts/install]}
  checks.unit: {argv: [./scripts/check, --ci], report: build/junit.xml}
  checks.browser: {argv: [./scripts/browser]}
```

Die eigene `factory.yaml` desselben Startups wählt die Funktionen
und ändert die Einstellungen einzelner Stationen.

```yaml
version: 1
extends: hub
workflows:
  feature:
    acceptance: local
    limits: {rework: 3}
    stations:
      approval: {wait_seconds: 86400}
      implement: {agent_turns: 60, step_seconds: 1800}
      verify:
        setup: [setup.local]
        checks: [checks.unit, checks.browser]
        on: {failed: {to: stop}}
      review:
        inputs: [testing.review-policy]
        instructions: Prüfe zuerst die Tests.
```

Die Variante `plan` übernimmt die Abnahmebedingungen des freigegebenen
Plans. Bei `local` beurteilen die KI-Stationen den Ergebnisbranch anhand
lokaler Nachweise. Die Auswahl erteilt keine Freigabe zur Veröffentlichung.
Ein Prüffehler verhindert weiterhin den Ergebnisbranch.

## Im Portfolio und im Factory Hub

Jedes Startup hat eine eigene `factory.yaml` und `startup-interface.yaml`.
Die Dateien werden normalerweise durch das Startup-Template angelegt.
Der Workspace enthält keine gemeinsame `factory.yaml`. Fehlen die Dateien
in einem älteren Startup, kann der Hub ihre Anlage vorschlagen und nach
Genehmigung in dessen Repository speichern.

Pro Station zeigt **Projekt & YAML** die verfügbaren Aktionen, Dokumente,
die wirksame Konfiguration und den eingelesenen Git-Stand. Chat und Designer
bereiten einen konkreten Dateiunterschied vor. **Genehmigen und in Git speichern**
schreibt die geprüften Dateien auf den angegebenen Branch. Ein geänderter
Ausgangsstand, Branchschutz oder fehlender Schreibzugriff verhindert die
Übernahme. Es entsteht keine zweite aktive Prozessdefinition in der Datenbank.

Unter **Auftrag & Modell**
wählst du Anbieter, Modell und Thinking. In der Hub-Konfiguration steht dafür
`effort` an der KI-Station. Fehlt das Feld, gilt `medium`. Bei `null` sendet der
Worker keine Stufe. Die Auswahl der Stufen hängt vom Modell ab. Codex liefert
unterstützte Stufen mit seiner Modellliste, soweit verfügbar.

| Gilt für | Einstellungen |
| --- | --- |
| Alle Stationen | `label`, `step_seconds` von 30 bis 3600 für den Worker-Job |
| KI | `instructions`, `inputs`, `acceptance`, `agent_turns` von 1 bis 100 |
| Freigabe | `wait_seconds` von 60 bis 2592000 für die menschliche Entscheidung |
| Prüfen | `setup` und `checks` in Ausführungsreihenfolge |
| Planreview, Prüfen, Review und zweite Meinung | Bei `revise`, `failed` bzw. `revise` ist alternativ zum üblichen Rückweg ein Stopp möglich |
| Gesamte Standardlinie | `limits.plan_revisions`, `limits.rework`, `limits.agent_turns`, `limits.step_seconds`, `acceptance` |

Im Designer der Standardlinie heißen die Übergänge `next` und verwenden direkte
Zielnamen. Die Projektdatei nutzt `on` mit `to`. Der Factory Hub weist Umgehungen
von Freigabe, Tests oder Review zurück.

## Nachweise und neuer Versuch

Der Factory Hub holt den gewählten Git-Ref bei jedem Start. Er prüft die Verträge,
Ressourcen und Aktionsnamen vor dem ersten Modellaufruf. Alle `checks.*`
müssen zugewiesen sein oder in `startup-interface.yaml` ausdrücklich
`selectable: true` erlauben. Eine Aktion, die nur zur Auswahl steht, wird bis
zu ihrer Zuweisung nicht ausgeführt. Der Worker startet `argv` direkt im frischen
Checkout. Ein fehlgeschlagenes Setup stoppt die Prüfung. Wer einen
JUnit-Bericht deklariert, muss ihn neu erzeugen. Fehler, ein fehlender
Bericht oder ausschließlich übersprungene Tests blockieren die Übergabe.
Nur vertrauenswürdige Projekte verbinden. Befehle laufen auf dem
gemeinsamen Worker, der für jedes Projekt die benötigten Werkzeuge braucht.

Der Lauf hält Konfiguration, Aktionsargumente, Ressourcenpfade und Git-Stand
fest. Eine Änderung von Modell und Thinking im laufenden Auftrag gilt nur für
weitere Besuche der gewählten Station in diesem Versuch. Der Worker übernimmt
beide Werte beim Start eines Besuchs und behält sie für alle Modellaufrufe
dieses Besuchs. Eine lokal hinterlegte Vertragsvorschau ist auf einen
direkten Folgecommit begrenzt, der ausschließlich beide YAML-Dateien
hinzufügt. Sobald der gewählte Branch die Schnittstelle enthält, gilt diese.

Bei einem abgebrochenen Versuch mit erfolgreicher Prüfung kann Windmill
denselben Kandidaten erneut prüfen. Der Factory Hub vergleicht unter anderem
Auftrag, Ausgangscommit, Freigabe, Spezifikation, Schreibrechte und
Anwendungsdateien. Frühere Nachweise sind als solche gekennzeichnet.
Der neue Versuch braucht eigene erfolgreiche Checks und ein neues Review.
Ein manueller Stopp wird respektiert. Das Format für Anzeige und Scorer steht
in [Prüfnachweise am Stationsbesuch](verification-evidence.md).

## Skills und Eingaben von Hand wählen

Im Designer eine KI-Station öffnen. Unter **In** stehen die Skills, Projektdateien
und Skripte vor dem Schritt. **Out** zeigt die Skripte danach. Im Reiter
**Skills & Eingaben** die Einträge in der gewünschten Reihenfolge anklicken und
**Auswahl speichern** wählen. Abwählen aller Einträge speichert eine leere
Liste. **Projekt & YAML** zeigt die genauen IDs und erlaubt weitere Änderungen
an den Stationsanweisungen. Eine offene Chat-Vorschau zuerst übernehmen oder
verwerfen. Im Lauf zeigt das Stationsmenü die Auswahl für diesen Versuch.

Beim lokalen Compose-Start importiert der Hub die SKILL.md aus den direkten
Unterordnern von `$CODEX_HOME/skills` (standardmäßig `~/.codex/skills`) und
`~/.agents/skills`. Für eine Aktualisierung ohne Neustart im Hub-Verzeichnis
`python3 windmill_factory/local_skills.py` ausführen und den Designer neu laden.
Die Dateien bleiben als private, nach Inhalt versionierte Kopien im Datenverzeichnis
des Hubs. Alte Auswahlen bleiben auf ihre Version festgelegt. Bei einem Wechsel
die bisherige Auswahl abwählen und die neue markieren. Verknüpfte Skill-Ordner sind zulässig.
Verknüpfte Dateien, versteckte Ordner und Begleitdateien werden ausgelassen. Maximal zwölf Skills und insgesamt
48.000 Zeichen pro Station. Nur vertrauenswürdige Skills ohne Zugangsdaten
verwenden. Der Text der gewählten Skills geht an den Modellanbieter dieser Station.
Ein Git-Projekt kann von sich aus keine lokalen Skills aktivieren.

## Die Linie im Gespräch ändern

Im Designer die ganze Fabrik oder eine Station wählen. Zum Beispiel
„Nutze Grill me im Planreview, ergänze eine zweite Meinung und erlaube zwei
Nacharbeiten.“ Der Agent schlägt Änderungen vor. Der Hub erzeugt daraus die
Linie und zeigt den Unterschied zum gespeicherten Stand.

- **Nur für einen Auftrag** öffnet die Auftragsbeschreibung. Beim Start gelten
  die geprüften Einstellungen für diesen Lauf. Ein neuer Versuch nutzt wieder
  den dann gültigen Standard. Ein veralteter Vorschlag muss erneuert werden.
- **Änderung genehmigen und in Git speichern** schreibt den angezeigten Diff
  ins ausgewählte Startup-Repository. Eine gemeinsame Workspace-Vorlage
  wird weder bearbeitet noch für fehlende Werte eingelesen.
- Für neue Projektfunktionen ergänzt der Chat `interface_additions` in der
  Vorschau. Der Diff zeigt auch die vollständige `startup-interface.yaml`.
  Beide Dateien werden nach Genehmigung in demselben Commit gespeichert.
  Bestehende Aktions-IDs dürfen nicht still ersetzt werden. Vor der Übernahme
  die Argumente prüfen. Auch die erste Schnittstelle kann so angelegt werden.

```yaml
version: 1
extends: hub
workflows:
  feature:
    limits: {plan_revisions: 3, rework: 2}
    line: {second_review: true}
    stations:
      plan_review:
        skills: [skills.grilling, skills.scope]
        before: [scripts.scope]
        after: []
```

Dazu gehört im Projekt zum Beispiel diese `startup-interface.yaml`.

```yaml
version: 1
resources:
  skills.scope: {path: skills/scope/SKILL.md}
actions:
  scripts.scope: {argv: [./scripts/check-scope]}
  checks.test: {argv: [./test]}
```

`skills.grilling` ist die eingebaute Variante für Spezifikation und Planreview.
Sie nutzt den Rückfrageweg des Hubs. Einzeldateien sind Text aus dem
Basiscommit. [Projektpakete](project-harness.md) unterstützen explizite Aktivierung und Werkzeuge. Lokale Codex-Skills wählt der Owner im Designer aus. Eine leere
Liste schaltet die jeweilige Auswahl aus. Die Skripte laufen in Listenfolge
vor und nach einem regulären Agentenergebnis, auch bei Rückfragen.
Der erste Skriptfehler beendet die Station mit Fehler. Das Ergebnis enthält
die Ausgaben unter `hooks`. Prüfungen an der Prüfstation bleiben verbindlich.

Der Browserfall in `tests/line-browser.cjs` prüft die Auswahl im Chat.
`tests/native/refinement.py` führt einen einmaligen Vorschlag über Windmill aus
und prüft Rückfrage und Ablehnung. `tests/native/test_coach_contracts.py`
prüft zusätzlich den Git-Vertrag, fehlende Skills, Skriptfehler und den Schutz
des letzten Reviews.

## Eigene Prüfstation vor der Abschlussprüfung

Das [Suchbeispiel](../tests/fixtures/engine-check/factory.yaml) ergänzt
`workflows.feature.stations` um `empty_state`. Der Builder übergibt seinen
erfolgreichen Stand an diese Station. Ein Erfolg führt weiter zu `verify`,
ein Prüfbefund zu `rework` oder `stop`. Weitere Prüfungen lassen sich auf
demselben Erfolgsweg verketten. Die Reihenfolge folgt den Übergängen. Der
Anzeigename darf sich ändern, die Stations-ID bleibt in Links und Besuchen
eindeutig. Die zugehörige
[Projektaktion](../tests/fixtures/engine-check/startup-interface.yaml)
führt einen Test für eine Suche ohne Treffer aus.

Der Hub löst die Projektdateien vom festgehaltenen Git-Stand auf.
Eine fehlende Aktion oder eine Abkürzung um die Freigabe bricht den Start ab.
Die Vorschau und neue Läufe verwenden dieselbe aufgelöste Linie. Nach einer
Änderung behält ein laufender Versuch seine Stationen, Anzeigenamen und
Übergänge. Bei einer Nacharbeit durchläuft der neue Kandidat beide
Prüfstationen erneut.

### Einstieg für weitere Linien

Die aufgelöste Struktur enthält `start`, `limits` und nach ID geordnete
`stations`. Jede Station gibt `role`, `kind`, `outcomes`, `next` und
`advance` an. `display` enthält Icon, Kurzname und Animation.
`retry` ordnet ein Ergebnis einem Limit in `limits` zu. Die beiden
Endziele heißen `complete` und `stop`. Windmill kompiliert diese Angaben
über `flow.definition({"flow": graph})`. Jeder gespeicherte Übergang nennt
den Besuch, das Ergebnis und sein tatsächliches Ziel.

`execution.start_record_run(factory_id, graph, actions, values, task)`
startet aus vertrauenswürdigem Hub-Code eine Linie ohne Projekt-Checkout.
Ein Skript erhält die Eingaben, das vorige Ergebnis und die letzte
menschliche Rückmeldung über `input.json` in seinem Arbeitsverzeichnis.
Der Beschluss ist an die vorgelegte Eingabe und den aktuellen Windmill-Job
gebunden. Das [native Beispiel](../tests/native/engine_check.py) führt mit
diesem Einstieg eine Messung mit zunächst zu wenigen Daten bis zur
erneuten Messung und menschlichen Entscheidung.

Für die Vorführung den Workspace `engine-a` in einer isolierten lokalen
Windmill-Instanz mit `scripts/install-windmill-native.py` installieren.
`ENGINE_DEMO_DATA` muss auf das Datenverzeichnis dieser Installation zeigen.
`tests/native/engine_check.py` dort ausführen, wo der Worker die angelegten
Git-Repositories und die lokale Modellgegenstelle erreichen kann. Der Test
schreibt die IDs und den aufgelösten Graphen nach `engine-demo/` im
Datenverzeichnis. Anschließend den Hub für `engine-a` starten und
`ENGINE_DEMO_URL` vor `node tests/engine-browser.cjs` setzen. Der Browsertest
prüft die Vorschau und öffnet beide Besuche derselben klickbaren Maschine.


### Zusätzliche Prüfungen im Designer vorführen

Öffne in der Standardlinie **Linie bearbeiten** und füge eine Prüfung hinzu.
Die Liste bietet zugewiesene `checks.*` aus `startup-interface.yaml` sowie
frei auswählbare Prüfaktionen aus demselben Vertrag. Freie Prüfaktionen
kennzeichnest du dort zum Beispiel so:

```yaml
actions:
  checks.empty_state:
    argv: [python3, -B, check_empty_state.py]
    report: empty-state.xml
    selectable: true
```

Der Designer speichert stabile Stations-IDs. Bezeichnung und Reihenfolge können
sich ändern. Der aufgelöste Graph setzt die zusätzlichen Prüfungen zwischen
den letzten Build-Schritt und die abschließende Pflichtprüfung. Die
Prüfaktionen von Stationen aus dem Projektvertrag bleiben erforderlich. Die
Vorschau, der nächste Auftrag und ein Coach-Vorschlag verwenden dieselbe
Validierung. Bereits gestartete Versuche verwenden ihren gespeicherten Graph.

Mit Docker Compose und den lokalen Hub-Images `startup-factory-windmill:latest`
und `startup-factory-worker:latest` kannst du die synthetischen Beispiele
im Workspace `engine-d` ausführen. Falls die Images fehlen, baut dieser
Aufruf sie aus dem Hub-Checkout:

```sh
FACTORY_DATA_DIR="$PWD/.local/demo/designer-runtime" POSTGRES_PASSWORD=build-only \
  docker compose build windmill worker
```

Verwende bei anderen Image-Namen
`ENGINE_D_WINDMILL_IMAGE` und `ENGINE_D_WORKER_IMAGE`. Die Compose-Datei
verwendet eine eigene Datenbank und schreibt ihre Daten in
`.local/demo/designer-runtime/`. Ein alternativer Datenpfad lässt sich über
`ENGINE_DEMO_DATA` setzen. Die Ports sind auf Loopback gebunden und
über `ENGINE_D_WM_PORT` und `ENGINE_D_UI_PORT` änderbar.
`ENGINE_D_SUBNET` kann ein freies lokales Docker-Subnetz setzen.

```sh
scripts/engine-designer-demo.sh seed
```

Öffne die ausgegebene Designer-Adresse. Lege „Leeren Zustand mit JUnit
prüfen“ mit `checks.empty_state` an. Optional kannst du davor eine zweite
Prüfung mit `checks.test` setzen. Speichere und starte den Auftrag
**Suchfunktion mit Nacharbeit**. Während der Lauf auf die Planfreigabe
wartet, kannst du die Prüfung im Designer umbenennen. Öffne den wartenden
Auftrag über seinen Lauf-Link und gib den Plan frei. Der erste Besuch meldet
bei Exit-Code 0 einen fehlerhaften JUnit-Bericht. Die Nacharbeit erzeugt einen
neuen Kandidaten und der zweite Besuch zeigt den bestandenen Bericht samt
neuem Commit. Der Coach zeigt bei **Freigabe überspringen** eine abgelehnte
Abkürzung und bei **Prüfung mit Coach benennen** eine gültige Vorschau.

Für die Integration mit A und B führe mit installiertem Playwright aus:

```sh
npm ci
npx playwright install chromium
scripts/engine-designer-demo.sh verify
```

Der Aufruf führt `tests/native/engine_check.py` und beide Browsertests aus.
Er verwendet die echte Hub-Oberfläche und echte Windmill-Jobs, Git-Commits
und Prüfprogramme. Das Modell antwortet über eine lokale Testgegenstelle.
Unter `.local/demo/` liegen die Screenshots und unter
`.local/demo/designer-runtime/designer.json` die IDs der vorführbaren Fabrik und des
Laufs. Der Workspace bleibt für die Vorschau erreichbar. Ein erneuter
Aufruf erzeugt frische synthetische Projekte.
