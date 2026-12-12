# Stationen und Projektfunktionen

Windmill führt die zehn Stationen des Hubs aus. Die Factory wählt Aktionen
über IDs. Jedes Startup legt die dazugehörigen Programme und Argumente in
`startup-interface.yaml` fest. Ein Projekt ohne Schnittstelle bleibt im
Portfolio sichtbar. Der erste Auftrag wartet auf einen gültigen Vertrag.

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
Git-Stand des Auftrags. Einstellungen im Hub, die vom eingebauten
Standard abweichen, haben Vorrang. Pro Station zeigt **Projekt & YAML**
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
| Planreview, Prüfen, Review | Bei `revise`, `failed` bzw. `revise` ist alternativ zum üblichen Rückweg ein Stopp möglich |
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
