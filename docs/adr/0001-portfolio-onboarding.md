# ADR 0001 · Wann ein Startup im Hub als verbunden gilt

Angenommen am 11. Dezember 2026.

## Anlass

Nach `startup factory register` enthielt das Portfolio einen Git-Eintrag. Der Import des Playbooks zeichnete daraus eine Halle mit neun Stationen. „Deine Factories“ blieb leer, weil Windmill weder ein Projekt mit Git-Revision noch eine damit verknüpfte Factory gespeichert hatte.

## Entscheidung

`projects.yaml` beschreibt die gewünschten Startups. Windmill speichert die tatsächlichen Repository-Verbindungen. Ein erfolgreiches Onboarding erfordert pro Eintrag ein lesbares Git-Repository, den aufgelösten Commit, ein persistiertes Projekt und eine Factory mit Verweis auf dessen ID. Der Onboarding-Befehl liest diese Verknüpfung nach dem Schreiben erneut und veröffentlicht anschließend die Portfolio-Ansicht. Beim Wiederholen bleiben Factory-ID, Prüfkommandos und Aufträge erhalten.

Der Gelände-Zähler verwendet dieselben aktiven Factory-Datensätze wie die Navigation. Eine reine Playbook-Vorschau trägt den Hinweis „Repository verbinden“. Wer die Factory über die CLI registriert, muss einen Fehler bei der Übernahme in einen angebundenen Hub erkennen und den Vorgang wiederholen können.

## Abnahme

In einem frischen Browser die Seitenleiste öffnen, die gespeicherte Factory auswählen und einen neuen Auftrag öffnen. Das Formular muss die Factory und ihr verbundenes Projekt nennen. Den Vorgang nach erneutem Onboarding wiederholen und die IDs vergleichen. Ein fehlender Modellanbieter wird gesondert angezeigt. Für diese Prüfung genügt ein geöffnetes Formular ohne Modellaufruf.

Für lokale Tests darf ein vorhandener Checkout als Quelle dienen, wenn sein GitHub-Origin mit dem Register übereinstimmt und die Worker ihn unter demselben Pfad schreibgeschützt lesen können. Der Test bleibt damit unabhängig von einem persönlichen GitHub-Token.
