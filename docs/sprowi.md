# Sprowi im Factory Hub

Windmill startet die Ideenrecherche und das Planreview. Ein lokaler Worker im Hub
betreibt die Docker Sandboxes. Die Standardlinie übernimmt Feature-Aufträge,
Freigaben, Verifikation und Veröffentlichung. Aus einem alten Auftrag wird
erst ein neuer Lauf, wenn du den Brief im Hub öffnest und den Lauf startest.

## Bestehendes Portfolio übernehmen

1. Beende alte Läufe. Pausiere auch externe Zeitpläne und Automationen in
   separaten Klonen. Sichere das Portfolio einschließlich ignorierter Dateien.
   Bei einem alten LaunchAgent zeigt der Import die betroffene plist an.
   Entlade nur diesen Agenten mit `launchctl bootout gui/$(id -u) "$PLIST"`
   und verschiebe die plist in dein Backup. Behalte Uhrzeit und Modell.
2. Setze `HUB` auf den absoluten Pfad der aktualisierten Hub-Installation.
   Führe im Portfolio mit Python ab 3.11 folgende Befehle aus.

```sh
python3 "$HUB/scripts/migrate-sprowi.py" .
python3 "$HUB/scripts/migrate-sprowi.py" . --apply
```

Der Import vergleicht die Dateien per SHA-256. Die private Kopie liegt in
`.factory-hub/sprowi/legacy/`. Einstellungen, Aufgaben, Versuche, Läufe,
Feedback und Verlauf liegen zusätzlich im aktiven Datenverzeichnis
`.factory-hub/sprowi/`. Dieses Verzeichnis separat privat sichern.
Die ausführbaren Module kommen ausschließlich aus dem installierten Hub.
Mit dem Import werden weder Aufträge gestartet noch Zeitpläne aktiviert.
Die bisherigen Modell- und Veröffentlichungsoptionen vor dem Start prüfen.
Die Option `publish.enabled` kann Ideen in das konfigurierte private Repository pushen.

3. Prüfe bei sauberem Git-Stand das Template-Update. Ersetze `$VERSION`
   durch die freigegebene Version. Bei Konflikten zuerst die Änderungen
   prüfen. Der abschließende Befehl verschiebt nur unveränderte Restdateien
   nach `retired/` und verweigert abweichende Dateien.

```sh
startup template update --version "$VERSION" --dry-run
startup template update --version "$VERSION"
python3 "$HUB/scripts/migrate-sprowi.py" . --finalize
mise run test
git status --short
```

4. Prüfe und committe die Änderungen. Bewahre eigene Anpassungen der bisherigen
   Skills auf. Entferne veraltete lokale Kopien von `sprowi-task` und
   `idea-personas` aus den Agentenverzeichnissen, nachdem du sie gesichert hast.
   Übertrage projektspezifische Prüfungen aus `projects/*.json` bewusst in
   `startup-interface.yaml`. Der Hub aktiviert keine importierten Shellbefehle
   als Feature-Prüfungen. Ideen bleiben als Markdown unter `ideas/`.
   Ein Rückweg ist ein separater Checkout des vorherigen Commits mit der
   gesicherten privaten Historie. Stoppe vor einem Wechsel den neuen Zeitplan.

## Zeitplan und lokale Befehle

Für eine manuelle Installation das Portfolio einmal mit
`python3 "$HUB/scripts/start-compose.py" --portfolio "$PWD"` verbinden.
Das initialisiert auch neue Portfolios. Node 24, yq, Git, Docker Desktop,
ein angemeldetes sbx mit `--skills=off` und ein Modellkonto werden für
die Recherche benötigt. Codex nutzt die lokale Anmeldung, Claude den
Keychain-Eintrag `SPROWI_CLAUDE`. Im Portfolio ausführen.

```sh
"$HUB/scripts/sprowi.sh" doctor --engine codex
"$HUB/scripts/sprowi.sh" discover status
"$HUB/scripts/sprowi.sh" discover schedule --engine codex --at 08:00
```

Erst nach Prüfung der Vorschau mit `--install` aktivieren. launchd nutzt die
lokale Zeitzone. Andere Scheduler rufen im selben Ordner
`"$HUB/scripts/sprowi.sh" discover run --engine codex` auf. Der Befehl liefert
eine Windmill-Job-ID. Der Hub muss laufen. Ohne Verbindung gibt es keinen
lokalen Ersatzlauf. Ein abgeschlossener Tag wird wiederverwendet.
`ideas --for <projekt>` fordert ausdrücklich eine weitere Recherche an.
Ergebnisse erscheinen nach Aktualisierung in der Ideenwerkstatt.
Bei Fehlern den Windmill-Job und `runs/_windmill/<job>/worker.log` prüfen.

`select <idee.md> <slug>` legt einen Versuchsplan an. Nach Festlegung der
Messwerte erzeugt `new <projekt> <name> --experiment <slug>` einen Brief
für die Standardlinie. Beobachtungen in `observation.json` eintragen und
mit `evaluate <slug>` auswerten. Für Feedback siehe `discover --help`.

## Tests

`node --test sprowi/*.test.mjs` prüft die Stationen mit lokalen Gegenstellen.
`python3 scripts/test-sprowi-update.py <template-checkout>` verwendet den
Startup-CLI und die Git-Historie ab v0.1.42. Für den Windmill-Test ausschließlich
eine frische separate Compose-Testinstallation verwenden. Mit
`FACTORY_HUB_PORT=<testport> python3 scripts/test-discovery-windmill.py`
werden zwei echte Jobs mit einem bereits geprüften Testarchiv gestartet.
