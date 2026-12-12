# Stationen und Projektfunktionen

Windmill führt die für den jeweiligen Auftrag festgehaltene Linie aus. Die Factory wählt Aktionen
über IDs. Jedes Startup legt die dazugehörigen Programme und Argumente in
`startup-interface.yaml` fest. Ein Projekt ohne Schnittstelle bleibt im
Portfolio sichtbar. Der erste Auftrag wartet auf einen gültigen Vertrag.

## Eine Linie pro Factory

Im Designer führt **Linie bearbeiten** zur Vorschau. Die Vorschau löst die
Projektfunktionen auf, ohne einen Modellaufruf oder einen Auftrag zu starten.
Nach der Übernahme gelten Änderungen nur für neue Aufträge und Versuche
dieser Factory. Für ein versioniertes Beispiel ergänze die Optionen in der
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
  Du kannst im Hub für jeden Job ein eigenes Modell wählen.
- `limits.rework: 1` erlaubt nach dem ersten Versuch eine weitere Runde.
  Bei Befunden beginnt die Umsetzung erneut. Alle Prüfungen und aktiven
  Reviews müssen am neuen Stand bestehen. Mit `0` endet der Auftrag beim
  ersten Befund. Ein Ergebnisbranch erfordert eine lückenlose erfolgreiche
  Prüfung und alle ausgewählten Reviews.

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

Die optionale `factory.yaml` desselben Startups wählt die Funktionen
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

## Im Portfolio und im Hub

Beim Onboarding übernimmt der Hub die gemeinsame `factory.yaml` mit
`extends: hub` aus dem Portfolio. Nach einer Änderung das Onboarding
erneut ausführen. Die Datei eines Startups ergänzt diese Vorgaben am
Git-Stand des Auftrags. Die im Designer gespeicherte Linie und ihr
Nacharbeitslimit haben Vorrang vor den Dateien. Weitere Einstellungen im Hub
haben Vorrang, wenn sie vom eingebauten Standard abweichen. Pro Station zeigt **Projekt & YAML**
die verfügbaren Aktionen, Dokumente, die wirksame Konfiguration und den
zuletzt eingelesenen Git-Stand. Speichern ändert die Einstellungen im
Hub. Die Quelldateien bleiben im Repository. Modell und Anbieter lassen
sich unter **Auftrag & Modell** auswählen.

| Gilt für | Einstellungen |
| --- | --- |
| Alle Stationen | `label`, `step_seconds` von 30 bis 3600 für den Worker-Job |
| KI | `instructions`, `inputs`, `acceptance`, `agent_turns` von 1 bis 100 |
| Freigabe | `wait_seconds` von 60 bis 2592000 für die menschliche Entscheidung |
| Prüfen | `setup` und `checks` in Ausführungsreihenfolge |
| Planreview, Prüfen, Review und zweite Meinung | Bei `revise`, `failed` bzw. `revise` ist alternativ zum üblichen Rückweg ein Stopp möglich |
| Gesamter Ablauf | `limits.plan_revisions`, `limits.rework`, `limits.agent_turns`, `limits.step_seconds`, `acceptance` |

Im nativen Hub-Editor heißen die Übergänge `next` und verwenden direkte
Zielnamen. Die Projektdatei nutzt `on` mit `to`. Der Hub weist Umgehungen
von Freigabe, Tests oder Review zurück. Die separate Vorschau für alte
Portfolio-Briefings nutzt weiterhin ihren eigenen Ablauf.

## Nachweise und neuer Versuch

Der Hub holt den gewählten Git-Ref bei jedem Start. Er prüft die Verträge,
Ressourcen und Aktionsnamen vor dem ersten Modellaufruf. Alle `checks.*`
müssen zugewiesen sein. Der Worker startet `argv` direkt im frischen
Checkout. Ein fehlgeschlagenes Setup stoppt die Prüfung. Wer einen
JUnit-Bericht deklariert, muss ihn neu erzeugen. Fehler, ein fehlender
Bericht oder ausschließlich übersprungene Tests blockieren die Übergabe.
Nur vertrauenswürdige Projekte verbinden. Befehle laufen auf dem
gemeinsamen Worker, der für jedes Projekt die benötigten Werkzeuge braucht.

Der Lauf hält Konfiguration, Aktionsargumente, Ressourcenpfade, Modellwahl
und Git-Stand fest. Eine lokal hinterlegte Vertragsvorschau ist auf einen
direkten Folgecommit begrenzt, der ausschließlich beide YAML-Dateien
hinzufügt. Sobald der gewählte Branch die Schnittstelle enthält, gilt diese.

Bei einem abgebrochenen Versuch mit erfolgreicher Prüfung kann Windmill
denselben Kandidaten erneut prüfen. Der Hub vergleicht unter anderem
Auftrag, Ausgangscommit, Freigabe, Spezifikation, Schreibrechte und
Anwendungsdateien. Frühere Nachweise sind als solche gekennzeichnet.
Der neue Versuch braucht eigene erfolgreiche Checks und ein neues Review.
Ein manueller Stopp wird respektiert.
