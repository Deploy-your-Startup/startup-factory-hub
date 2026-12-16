# ADR 0007 · Ein Projekt-Harness für Fabrik und interaktive Arbeit

15. Dezember 2026 · Architekturentscheidung für den Ausbau. Ergänzt
[ADR 0004](0004-factory-engine.md) und [ADR 0006](0006-process-files-in-git.md).
[Umsetzungsplan und Abnahme](../harness-plan.md)

## Warum zwei getrennte Änderungen wichtig sind

Hat das Review den Fehler übersehen, weil die Station zu wenig Kontext bekam
oder weil der Test im Projekt nichts überprüft? Wir wollen beides einzeln
ändern, an derselben Aufgabe ausprobieren und getrennt zurücknehmen können.

## Ein Startup, zwei Arbeitsweisen

- **Interaktiv** arbeitet der Owner lokal mit einem Agenten wie Codex oder
  Claude Code. Er kann einen Skill ausdrücklich wählen, eine Rückfrage
  beantworten und einzelne Projektaktionen ausführen. Die lokale Arbeit
  muss ohne laufenden Hub und ohne Windmill möglich bleiben.
- **Fabrik** führt dieselben Projektfähigkeiten anhand einer Produktionslinie
  aus. Windmill steuert den Ablauf. Die Engine prüft Nachweise, Grenzen und
  Freigaben. Der Owner kann bei offenen Entscheidungen eingreifen.

Beide Wege lesen denselben Git-Stand. Ein lokaler Versuch erzeugt weder eine
Freigabe noch einen verbindlichen Prüfnachweis. Beim Wechsel in die Fabrik
wählt der Owner einen Commit. Die Fabrik prüft ihn erneut. Unterschiede
bei Laufzeiten, verfügbaren Werkzeugen oder Rechten werden vorab angezeigt.
Private Konten, lokale Freigaben und Secrets bleiben außerhalb von Git.

## Was gehört wohin?

| Bereich | Verantwortung |
| --- | --- |
| Produktionslinie | Die aufgelöste `factory.yaml` legt Reihenfolge, Modell, Limits, Skill-Auswahl und erlaubte Aktionen je Station fest. |
| Projekt-Harness | Das Startup versioniert `factory-interface.yaml`, Skill-Pakete, Skripte, Tests, Architekturkontext und weitere Projektaktionen zusammen mit seinem Code. Die Schnittstelle ordnet stabilen Namen die konkreten Ressourcen und Befehle zu. |
| Laufzeit | Ein Adapter übergibt den gewählten Skill an die unterstützte Agentenlaufzeit. Der Ausführer prüft Rechte, protokolliert Aufrufe und begrenzt Ausgaben. |

Eine neue Projektaktion braucht keine Fallunterscheidung im Hub. Interaktive
Nutzung und Fabrik verwenden denselben Projekteinstieg. Lokale Agenten dürfen
dafür ihre eigenen Verweise auf das Paket nutzen. Keine zweite Kopie der
Skill-Inhalte im Template oder in Windmill pflegen.

## Explizite Aktivierung als Ziel

Für einzelne Dateien hängt der Worker Skill-Text an den Prompt.
[Verzeichnis-Pakete](../project-harness.md) aktiviert der Harness ausdrücklich. `skills.grilling` ist eine
eingebaute Anweisung. Lokale Codex-Importe speichern einzelne Markdown-Dateien.
Diese Bestände bleiben als Textanweisungen erkennbar. Sie liefern keinen
Nachweis, dass eine Laufzeit einen installierten Skill aktiviert hat.

Ein Paket umfasst Einstieg, Referenzen, Skripte und Assets unter einer
geprüften Projektwurzel. Sein Hash deckt auch die Begleitdateien ab.
Pfade außerhalb der Wurzel und unerlaubte Verweise werden abgelehnt.
Die Station wählt eine ID und eine Art der Nutzung.

- **Erforderlich** bedeutet explizite Aktivierung vor der fachlichen Arbeit.
  Unterstützt der Adapter sie nicht, endet die Vorprüfung vor dem Modellaufruf.
  Fehlt die Bestätigung, bleibt die Station blockiert.
- **Verfügbar** bedeutet zunächst nur ID und Kurzbeschreibung. Bei Bedarf
  aktiviert der Agent das Paket. Referenzen lädt er gezielt. Der Bericht
  unterscheidet angeboten, angefordert, bestätigt und fehlgeschlagen.

Ein lokal ausgewähltes Grill-me-Paket soll so dieselben Rückfragen ermöglichen
wie im Fabriklauf. Eine Aktivierung belegt allein den Aufruf. Ob die Fragen
eine offene Produktentscheidung klären, beurteilen wir separat.

`before` und `after` bleiben feste Schritte. Vorgeschlagene `tools` erlauben
gezielte Aufrufe benannter Aktionen während der Arbeit. Der Ausführer prüft
Stationsfreigabe, Argumente, Arbeitsverzeichnis und Limits. Eine freie Shell
kann diese Grenzen umgehen und darf in einem eingeschränkten Profil nicht
verfügbar sein. Ein Skill erteilt keine Rechte. `checks` laufen unabhängig
am zu prüfenden Commit. Ein Testaufruf des Agenten ersetzt sie nie.

## Windmill als Ausführer

Vor jeder Erweiterung Build, OSS-Edition, Worker-Tags und effektive Rechte
prüfen. Bestehende Flows, Schleifen, Pausen, Zeitpläne, Secrets und Joblogs
weiterverwenden. Die Steuerung nutzt `factory-control`, Projektarbeit
`factory-work`. Die Tags bestimmen die Zustellung. Isolation und Zugriff
sind zusätzlich zu prüfen.

Native Agenten mit Script-Tools und gefiltertem HTTP-MCP zunächst lesend
erproben. Ein Werkzeug löst die erlaubte Projektaktion am fixierten Stand
auf. Der Agent erhält nur das benötigte Ergebnis. Keine vollständigen
Repositories oder Skill-Kataloge an das Modell senden. Parallele Schritte
nur für unabhängige Prüfungen, technische Wiederholungen nur für sichere,
wiederholbare Operationen einsetzen.

Git-Arbeitsbereiche, Paketauflösung, Budgetpausen, Freigaben und Nachweise
pro Commit bleiben im Hub, bis der Pilot Gleichwertigkeit zeigt. Diese
Regeln schützen den Projektstand und die Entscheidungen des Owners.
Keine zweite Jobwarteschlange und kein zweiter Workflow-Generator.

## Vergleich und Übernahme

Pro Versuch Produktbasis, freigegebenen Auftrag, aufgelöste Linie samt
Modell und Defaults, Harness samt Abhängigkeiten, Laufzeit und externe
Bewertung getrennt fixieren. Für Linie und Harness jeweils Git-Herkunft
und Inhalts-Hash speichern. Zwei Repositories sind dafür nicht nötig.
In frischen lokalen Kopien nur den gewählten Unterschied zulassen. Bei
unklaren Abhängigkeiten oder weiteren Änderungen den Vergleich sperren.

| Frage | Produktionslinie | Harness |
| --- | --- | --- |
| Hilft ein zusätzlicher Review? | Review ergänzen | identisch |
| Hilft ein besserer TDD-Skill? | identisch, gleiche Skill-ID | Paket ändern |
| Hilft ein anderes Modell? | Modell ändern | identisch |

Bewertung, Startaufgabe und Budget bleiben gleich. Bei Änderungen der
Projekttests bleibt ein unabhängiger Verhaltenstest fixiert. Kosten,
Tokens, Zeit, Nacharbeit und Fehlalarme neben der Qualität zeigen.
Unbekannte Werte bleiben unbekannt. Kein Versuch veröffentlicht Ergebnisse
oder ändert einen laufenden Auftrag. Der Owner entscheidet über die
Übernahme. Der Schreibpfad aus ADR 0006 bleibt auf die beiden Vertragsdateien
begrenzt. Paket-, Skript- und Teständerungen folgen dem Projekt-Review.
