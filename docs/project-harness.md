# Projektpakete lokal und in der Fabrik nutzen

Der Einstieg ist ein Git-Commit im Startup. Lege zum Beispiel
`harness/export/SKILL.md`, `harness/export/references/roles.md` und
`harness/export/scripts/policy.py` an. Beschreibe im Skill, wann der Agent
die Referenz lesen und die Aktion `scripts.policy` aufrufen soll. Der Ordner
darf auch Assets enthalten. Ein Paket erteilt keine Ausführungsrechte.

In der `factory-interface.yaml` des Startups stehen die verfügbaren Ressourcen
und festen Befehle. Passe den Testbefehl an dein Projekt an.

```yaml
version: 1
resources:
  skills.export: {path: harness/export}
actions:
  scripts.policy: {argv: [python3, -B, harness/export/scripts/policy.py]}
  checks.test: {argv: [python3, -m, unittest]}
```

Die `factory.yaml` wählt pro Agentenstation aus.

```yaml
version: 1
extends: hub
workflows:
  feature:
    stations:
      specify:
        skills: [skills.export]
        available_skills: []
        tools: [scripts.policy]
      verify:
        checks: [checks.test]
```

Im Designer unter **Skills** die Pakete und Projektaktionen auswählen und
den Git-Diff prüfen. Ein Paket gehört entweder in `skills` oder in
`available_skills`. Unter `skills` aktiviert der Harness das Paket vor der
ersten Modellanfrage. Bei Bedarf sieht der Agent zunächst nur ID, Beschreibung
und Git-Baum. Dann kann er selbst `activate_skill` aufrufen. Ein Pfad auf
eine einzelne Datei bleibt eine Textanweisung. Die eingebauten
`skills.grilling` und importierten `skills.codex.*` bleiben Text. Für ein
eigenes Grill-me-Paket eine andere ID wie `skills.grill-me` verwenden.

## Interaktiv

Starte das Skript aus dem Startup-Repository. Nutze den absoluten Pfad zum
Hub-Checkout oder nimm sein Verzeichnis `scripts/` in den PATH auf. Es
genügen Git, Python 3 und uv oder die eingerichtete Python-Umgebung des Hubs.
Windmill und ein laufender Hub sind lokal nicht erforderlich.

```sh
startup-harness --station specify list
startup-harness --station specify activate skills.export
startup-harness --station specify read skills.export references/roles.md
startup-harness --station specify run scripts.policy
```

Für lokale Agenten in der Projektanleitung festhalten, dass sie zuerst
`list` lesen, gewählte Pakete mit `activate` laden und deren Anweisungen
innerhalb des Auftrags befolgen. Die Befehle liefern JSON für Codex, Claude
Code oder einen Menschen. Jeder CLI-Aufruf ist unabhängig. `read` aktiviert
das betreffende Paket, `run` prüft die Pflichtpakete. Änderungen an
Verträgen und Paketen zuerst committen. Projektaktionen laufen im aktuellen
Arbeitsverzeichnis und können daher auch lokale Anwendungsänderungen sehen.
Lokale Ergebnisse sind keine Freigaben.

## Rechte und Nachweise

- `tools` enthält nur registrierte `scripts.*` und `checks.*`. Es ersetzt
  die freie Shell der Station. `tools: []` lässt keine Projektaktionen zu.
  Ohne das Feld bleibt die bisherige Shell verfügbar. Entfernen im YAML
  stellt den Standard wieder her. Auch bei eingeschränkter Auswahl bleiben
  fest konfigurierte Hooks und unabhängige Prüfstationen aktiv.
- `run_action` akzeptiert ausschließlich die ID. Argumente kommen aus dem
  Projektvertrag. Prüfe ausführbaren Projektcode und indirekte Abhängigkeiten
  vor dem Start. Eine Befehlsliste isoliert kein Betriebssystem. Nur eigene
  vertrauenswürdige Projekte auf dem Worker ausführen. Die lokale CLI
  begrenzt nur ihre eigenen Aufrufe, keine sonstigen Werkzeuge des lokalen
  Agenten.
- Für Pakete liest der Harness Git-Blobs vom fixierten Basisstand. Bis zu
  128 reguläre Dateien je Paket, je 4 MiB, keine Symlinks. Der Einstieg und
  Textreferenzen sind UTF-8 mit maximal 48.000 Zeichen und 256 KiB.
  Binäre Assets sind im Checkout für Projektbefehle verfügbar. Referenzen
  über `read_skill_file` laden. Die eingeschränkte Station kann benannte
  Eingaben und zugewiesene Planunterlagen über `read_project_input` lesen.
- Die Stationsdetails zeigen Aktivierung, Dateiaufrufe und Aktionen.
  Der Git-Baum identifiziert auch Änderungen an Begleitdateien. Ein erfolgreicher
  Aufruf sagt nichts über die Güte der Antwort aus. Prüfe Varianten an
  denselben Aufgaben und behalte die verpflichtenden Checks bei.
- Windmill OSS 1.600.0 übernimmt Jobs, Worker, Freigaben und Fortsetzung.
  Git-Snapshot, Werkzeugfreigabe und Aktivierungsbeleg liegen im gemeinsamen
  Harness, weil der lokale Weg ohne Dienst funktionieren muss. Es ist keine
  anbieterspezifische Slash-Command-Integration erforderlich.

## Bestehende Projekte umstellen

Mit `git mv startup-interface.yaml factory-interface.yaml` den Projektvertrag
umbenennen und die Änderung committen. Inhalt und Version bleiben gleich.
Hub und CLI zuerst aktualisieren. Alte Commits bleiben lesbar. Liegen beide
Namen vor, die Inhalte zusammenführen und nur `factory-interface.yaml` behalten.
