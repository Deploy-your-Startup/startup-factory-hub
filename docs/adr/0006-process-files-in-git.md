# ADR 0006 · Prozessänderungen genehmigen und in Git speichern

Entscheidung vom 14. Dezember 2026. Präzisiert ADR 0003 und ersetzt die dort
beschriebene Vererbung aus Portfolio und gespeicherten Hub-Einstellungen.

Jedes Startup besitzt seine eigene `factory.yaml` und `startup-interface.yaml`.
Die initiale Prozessdatei stammt normalerweise aus dem Startup-Template.
Das Startup-Factory-Repository enthält keine gemeinsame Prozessdatei.
Die Prozessdefinitionen werden nicht aus dem Workspace geerbt oder kopiert.
Fehlen einem älteren Startup die Dateien, kann der Hub ihre Anlage gegen seine
eingebauten Engine-Standardwerte vorbereiten; die Genehmigung schreibt sie
ausschließlich in dieses Startup.

Designer und Auftragsformular zeigen die fehlenden Dateinamen mit der Aktion
**Initialisieren**. Dafür liest der Hub am aktuellen Git-Stand Projektdateien
und gängige Build-/Testdefinitionen; der Agent kann weitere Dateien recherchieren
oder nach fehlenden Befehlen fragen. Der Vorschlag darf ausschließlich die
fehlenden Verträge anlegen. Bestehende Dateien werden dabei nicht verändert,
Projektbefehle nicht ausgeführt. Eine separate Genehmigung schreibt die Dateien.

Der Hub liest die aktive Prozessdefinition aus dem verbundenen Git-Branch.
Der Chat und die manuellen Designer-Einstellungen erzeugen geprüfte Änderungen
an diesen Dateien. Die menschliche Genehmigung gilt für Repository, Branch,
Ausgangscommit und Dateiunterschied. Der feste Schreibpfad darf ausschließlich
`factory.yaml` und `startup-interface.yaml` ändern. Der Agent selbst erhält
keine allgemeine Shell oder zusätzliche Git-Schreibrechte.

Die Übernahme erstellt einen Commit und überträgt ihn ohne Force-Push auf den
konfigurierten Branch. Sie erfordert dessen Schreibfreigabe. Geschützte Branches,
veraltete Vorschläge und ungespeicherte Änderungen eines lokalen Quellcheckouts
führen zu einem sichtbaren Fehler. Es gibt keinen Ersatzspeicher für aktive
Prozesse, wenn Git das Schreiben ablehnt. Wer einen geschützten Hauptbranch
nutzt, muss einen geeigneten Prozessbranch verbinden oder die Änderung extern
über den üblichen Pull-Request-Weg übernehmen.

Windmill speichert weiterhin Konversationen, Genehmigungen und Ausführungsdaten.
Ein Auftrag hält die aufgelöste Konfiguration und die verwendeten Git-Stände
fest. Ein späterer Prozesscommit verändert keinen alten Auftrag. Frühere
Hub-Konfigurationen werden nicht gelöscht; der Editor kann sie als Entwurf für
eine ausdrücklich genehmigte Migration laden. Sie überschreiben Git nicht.

Die generische Engine-Vorlage des Hubs bleibt über `extends: hub` verfügbar.
Sie beschreibt unterstützte Operationen und verbindliche Freigabegrenzen.
Das ist keine Vererbung einer Prozessdefinition aus dem Workspace.

Verhaltenstests: `tests/native/test_process_files.py` prüft echte lokale
Git-Repositories, fehlende Schnittstellen, konkurrierende Änderungen,
unveränderte andere Startups und Workspaces ohne gemeinsame Prozessdatei.
`tests/native/process_files.py` und `tests/process-files-browser.cjs` prüfen
Genehmigung und Speicherung durch die Oberfläche und echte Windmill-Jobs
im isolierten Testworkspace `factory-process-test`. Der Modellanbieter ist
eine lokale Testgegenstelle; es werden keine externen Modelle aufgerufen.
