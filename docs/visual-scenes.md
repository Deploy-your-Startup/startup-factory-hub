# KI wählt die Bilder für einen Pull Request

Das Startup stellt einmal einen Browser-Test mit einer Hilfsfunktion für Aufnahmen bereit.
Die KI wählt bei der Umsetzung aus dem Auftrag und der Änderung die wichtigen Zustände,
Bildschirmgrößen und Testdaten. Sie schreibt dafür einen kleinen Test in einen bereits
freigegebenen Projektpfad. Die Factory gibt der KI dafür keine neuen Schreibrechte.

In `startup-interface.yaml` legt das Projekt den Befehl, das Ausgabeverzeichnis und
die Anleitung für den Test fest. Dieses Beispiel setzt einen eigenen Testtreiber voraus.

```yaml
version: 1
actions:
  checks.visual:
    argv: [bash, tests/visual.sh]
    evidence:
      ai:
        directory: tests/review-images
        guide: >-
          Replace tests/review.ts with a Playwright test for the changed journey.
          Use await capture(page, id, title) once per scene on each revision.
          Use deterministic demo data. For nonvisual changes write only
          // no-ui: followed by the reason.
```

In `factory.yaml` ergänzt das Startup die vorhandenen Checks unter
`workflows.feature.stations.verify.checks`, etwa `[checks.local, checks.visual]`.
Die letzte Prüfstation unterstützt eine Bildprüfung. Fest vorgegebene Paare mit
`evidence.screenshots` bleiben gültig. Ohne ausgewählte Aktion bleibt der Ablauf unverändert.

## Was der Testtreiber liefern muss

1. Prüfe, dass das Szenario zum aktuellen Auftrag gehört. Verwende beim nächsten
   Auftrag kein altes Skript. Beim zusammengefassten Liefercommit ist `HEAD^` die Basis.
2. Starte beide Versionen isoliert mit denselben synthetischen Daten. Spiele
   das Szenario auf beiden durch. Bei einer neuen Seite zeigt das Vorher-Bild
   den bisherigen Einstieg. Nutze keine privaten Nutzerdaten oder Zugangsdaten.
3. Erstelle das vorher fehlende, von Git ignorierte Ausgabeverzeichnis.
   Schreibe eine UTF-8-Datei `scenes.json` mit bis zu 16 KiB, z. B.
   `[{"id":"empty-search","title":"Keine Treffer auf dem Handy"}]`.
   Lege daneben `empty-search-before.png` und `empty-search-after.png` ab.
   Es gelten 1 bis 6 eindeutige IDs aus a–z, 0–9 und Bindestrichen (maximal 48 Zeichen),
   Titel bis 100 Zeichen, gleiche Abmessungen pro Paar, maximal 5 MiB je PNG
   und insgesamt 20 MiB. Dateipfade werden aus dem Vertrag und der ID abgeleitet.
4. Eine Änderung ohne sichtbaren Effekt braucht stattdessen einen expliziten
   Grund wie `{"no_ui":"Nur ein Datenbankindex wurde ergänzt"}`. Der Testtreiber
   sollte diese Ausnahme bei Änderungen an Oberflächen ablehnen. Fehlende
   Nachweise und leere Listen lassen die Prüfung scheitern.

Der Hub prüft die Dateien und bindet ihre Hashes an den geprüften Commit.
Für PRs benötigt er Schreibzugriff auf ein separates privates Repository
(`evidence_repo` im Portfolio). Wer die Bilder sehen soll, braucht dort Lesezugriff.
Die Auswahl lässt sich im Review kontrollieren. Die Prüfung bewertet weder die
Gestaltung noch die fachliche Vollständigkeit der Motive.
