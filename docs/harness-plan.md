# Projekt-Harness ausprobieren und vergleichen

Zu [ADR 0007](adr/0007-projekt-harness.md). Ziel ist ein wiederholbarer Versuch
an einer Station. Der Owner kann eine Variante testen, die Wirkung prüfen und
sie verwerfen, ohne den aktiven Prozess zu verändern.

## 1. Ausgangslage festhalten

- Den bestehenden [Review-Vergleich](review-comparison.md) als Kontrollfall
  ausführen. Fehler, schwache Tests, Fehlalarm und Modellabbruch getrennt zeigen.
- Die aufgelöste Linie und den Projekt-Harness getrennt erfassen. Aufgabe,
  Startcommit, Modellversion, Bewertungsregel und Budget am Versuch anzeigen.
  Eine geänderte Referenzdatei muss den Paket-Hash ändern.
- Ein zweites Projekt mit anderem Testbefehl und umbenannter Station einbeziehen.
  Die Engine darf keine Projekt-, Skill- oder Modellnamen voraussetzen.

## 2. Ein Paket auf zwei Wegen verwenden

- Ein Projekt fügt ein Skill-Paket hinzu, verbessert ein Skript, ergänzt
  Tests und Architekturkontext und registriert eine weitere Aktion. Alle
  fünf Änderungen bleiben einzeln überprüfbar. Die Linie bleibt unverändert,
  solange sich nur die Implementierung einer bestehenden ID ändert.
- Zuerst eine lesende Planungsstation testen. Dasselbe Paket lokal explizit
  aufrufen und über die Fabrik anfordern. Paket-Hash, erlaubte Aktion,
  Rückfrage und Antwort vergleichen. Einen fehlenden Adapter, eine fehlende
  Datei und einen gesperrten Aufruf als sichtbare Fehler prüfen.
- Bestehende Text-Skills behalten ihre bisherige Bedeutung. Für die neuen
  Paketverweise erst nach dem Adaptertest ein kompatibles Format festlegen.

## 3. Windmill-Pilot vor der Wahl der Laufzeit

Den [Suchrundgang](../demos/engine-search/README.md) in einem isolierten
Workspace ausführen. Build, Edition, Job-Tags und Rechte mit dem tatsächlich
eingesetzten Konto festhalten. Ein erfolgreicher Admin-Test genügt nicht.

| Versuch | Abnahme |
| --- | --- |
| Nativer Agent mit Script-Tool | Lesende Aktion läuft auf dem vorgesehenen Worker und liefert ein begrenztes Ergebnis. |
| Gefiltertes HTTP-MCP | Zulässige Aktion funktioniert. Gesperrte Aktion ist auch beim direkten Aufruf verweigert. Kein Shell-Ausweg. |
| Budgetpause und Fortsetzung | Gleiches Paket und gleiche Eingaben. Bestätigte Aktion wird kein zweites Mal ausgeführt oder berechnet. |
| Parallele Checks und technischer Retry | Unabhängige Belege bleiben demselben Commit zugeordnet. Fachliches Scheitern löst keinen technischen Retry aus. |

Je Versuch Unterstützung, Einschränkung oder fehlende Funktion dokumentieren.
Bis zur erfolgreichen Abnahme bleibt der vorhandene Ausführer zuständig.

## 4. Varianten im Designer testen

Vom Stationsbesuch aus eine Variante erstellen, den Unterschied zeigen und
in getrennten Checkouts ohne Veröffentlichung ausführen. Die drei Vergleiche
aus ADR 0007 einzeln testen. Reihenfolge A/B und B/A wechseln. Fehlerhafte
und bereits korrekte Aufgaben einbeziehen. Ein höherer Score bei einem
fehlgeschlagenen Verhaltenstest darf nie zur automatischen Übernahme führen.

## 5. Tokenbedarf mit Qualität vergleichen

Die bisherige Textübergabe gegen Kurzbeschreibung und gezieltes Nachladen
messen. Jeweils einen ungenutzten und einen aktivierten Skill prüfen.
Alle Modellrunden, Tool-Ausgaben, Cache-Anteile und Wiederaufnahmen
berücksichtigen. Lokale Tokenzählung als Schätzung getrennt ausweisen.
Bei fehlenden Verbrauchsdaten bleibt der Gesamtverbrauch unbekannt.
Eine Einsparung nur bei gleicher Aufgabenqualität und vollständigen
Nachweisen behaupten. Kleine Pflichtanweisungen dürfen direkt geladen
werden, wenn eine zusätzliche Runde teurer wäre.
