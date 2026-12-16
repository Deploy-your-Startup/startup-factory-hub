# Produktabnahme

Öffne bei Sprowi **Produktabnahme** oder an der Ergebnisstation **Ergebnis
ansehen**. Wähle eine Lieferung und eine Szene. Die Pfeiltasten im Auswahlfeld
wechseln den Vergleich. Ein Klick vergrößert das Bild. Der Hub liest die
geprüften Bildpaare bei Bedarf aus dem privaten Datenvolume. Berechtigte
Workspace-Nutzer mit Zugriff auf die Aktion können die Bilder in den
Windmill-Jobresultaten lesen. Verwende ausschließlich synthetische Daten.

## Was die Linie entscheidet

Unter `workflows.feature.publish` in `factory.yaml` festlegen. Diese Felder
ergänzen die vorhandene Konfiguration. Die Entscheidung benötigt eine
Bestätigung für den angezeigten Liefercommit.

| Feld | Vorgabe | Option |
| --- | --- | --- |
| `on_accept` | `record` speichert die Freigabe | `merge` fordert nach Bestätigung einen regulären Merge des prüfbaren, offenen PR an. Erfordert `mode: pull_request` und `draft: false`. |
| `on_reject` | `record` verwirft das Ergebnis im Hub | `close_draft` schließt den zugehörigen Draft. Erfordert `mode: pull_request` und `draft: true`. |
| `preview_resource` | leer | ID einer JSON-Ressource für eine Vorschau |

GitHub prüft den Merge selbst. Berechtigungen und Branch-Regeln gelten
weiterhin. Bei geändertem Stand, fehlender Freigabe oder laufender Prüfung
später erneut prüfen. Der Hub aktiviert keine Merge-Warteschlange.
**Nacharbeit starten** erzeugt für einen Einzelauftrag einen neuen Versuch
mit ergänzter Aufgabenbeschreibung. Die vorherige Lieferung bleibt erhalten.
Für laufende Aufträge gibt es weiterhin **Abbrechen**.

## Eine Vorschau anbieten

Das Projekt betreibt die Vorschau selbst und verantwortet Testdaten, Zugriff
und Abschaltung. Für eine vorhandene Vorschau in `factory-interface.yaml`
unter `resources` den Eintrag `preview.web: {path: docs/preview.json}` ergänzen.
In der Linie `preview_resource: preview.web` auswählen. Beispielinhalt der Datei

```json
{"url":"https://demo.example.org/features/{sha}/","hint":"Mit dem Demo-Konto ausprobieren."}
```

Der Hub ersetzt `{sha}` durch den vollständigen Liefercommit. Auch lokale
URLs wie `http://127.0.0.1:8080/` sind möglich. Eine feste URL kann sich
ändern. Sie belegt allein keinen geprüften Stand. Keine Tokens, Passwörter
oder signierten URLs eintragen.

Für eine nachträglich gestartete Umgebung kann der Betreiber im privaten
Datenvolume `previews/<run-id>/<liefer-sha>.json` im gleichen Format
bereitstellen. Dieser Eintrag hat Vorrang. Optional blendet `expires` als
Unix-Zeit in Sekunden den Link ab dem angegebenen Zeitpunkt aus. Zum Entfernen
der Zuordnung die Datei löschen. Das Herunterfahren bleibt Aufgabe des
Betreibers. Der Hub rendert den Link in einem neuen Tab und ruft die URL
serverseitig nicht auf.
