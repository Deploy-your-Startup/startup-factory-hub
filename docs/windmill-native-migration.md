# Windmill-Migration – umgesetzt

Stand: 9. Dezember 2026. Die lokale Anwendung auf Port 8787 verwendet Windmill als einzige Ablauf- und Jobplattform. Der frühere FastAPI-Server und dessen Scheduler sind beendet und aus der aktiven Anwendung entfernt.

## Ersetzte Bausteine

| Vorher | Jetzt |
|---|---|
| Factory-REST-API | Oberfläche startet einzelne authentifizierte Windmill-Skripte |
| Python-Scheduler mit `tick` und `transition` | Native Windmill-Flows mit Branches und While-Loops |
| Freigabe in eigener Zustandsmaschine | Native Suspend-/Resume-Schritte mit zusätzlicher Plan-Digest-Prüfung |
| Windmill-Job ruft `/internal/execute` auf | Direkte Ausführung des Fachschritts im Worker |
| Neuer Docker-Container je Job | Dauerhafter Worker, eigener Git-Checkout je Prozessbesuch |
| SQLite als Factory-Datenbank | Windmill-Ressourcen und Secret-Variablen |
| RAM-/tmpfs-Limits pro Job | Kapazitätsgrenzen der dauerhaften Worker |
| In-Memory-Anmeldeversuch | Persistierter Gerätecode-Versuch mit eigenem Windmill-Job |

Die vorhandene Oberfläche, Git-Schreibregeln, Modelle, Beratungen, Artefakte und Kommentaransichten bleiben erhalten. Ablaufmetadaten für die Darstellung sind keine zweite ausführbare Ablaufsteuerung. Neue Skriptinstallationen erzeugen unveränderliche Codekopien und Windmill-Skriptversionen.

## Bezug zum früheren Node-Fehler

Das frühere Job-Setup setzte `HOME=/tmp` und band `/tmp` als `noexec`-tmpfs ein. Damit konnte mise unter HOME eine ausführbare Node-Datei installieren, während der Kernel ihre Ausführung trotzdem verweigerte. Ein reproduzierter Test mit einer Datei mit Ausführungsrechten zeigte denselben Fehler auf `noexec` und erfolgreiche Ausführung auf einem ausführbaren Mount. Die ursprünglichen Logs des betroffenen Laufs allein belegen weiterhin nur `Permission denied (os error 13)`.

Der neue Startpfad verwendet ein persistentes, ausführbares Worker-HOME und keinen zusätzlichen Job-Container. Ein Test prüft die Ausführung eines Werkzeugs aus HOME. Andere Umgebungsfehler – fehlende Dienste, Pakete, Rechte oder falsch eingebundene Datenträger – werden dadurch nicht automatisch behoben. Der historische Auftrag wurde nicht erneut ausgeführt und seine Fachprüfungen werden nicht als erfolgreich ausgegeben.

## Übernahme und Nachweise

1 Projekt, 2 Factories, 7 Läufe und 65 Prozessbesuche wurden anhand ihrer IDs mit dem SQLite-Altbestand abgeglichen. Der noch wartende alte Lauf ist archiviert; neue Versuche laufen ausschließlich in Windmill. Das ursprüngliche SQLite-Abbild und der alte Code bleiben als lokale Rückfallkopie erhalten.

Geprüft wurden echte Windmill-Flows mit lokalem Modellersatz: erfolgreicher Auftrag samt separatem Ergebnisbranch, Rückfrage/Antwort, veraltete Freigabe, Revision, Nacharbeit, Null-Nacharbeitsbudget, Abbruch und unerlaubte Dateiänderung. Die Gerätecode-Anmeldung wurde mit einer lokalen Codex-Testgegenstelle über getrennte Jobs getestet. Browserprüfungen decken die native API-Anbindung sowie bestehende Kommentar- und Statusfunktionen ab.

Die Compose-Konfiguration ist geprüft; ein vollständiger neuer Image-Build ist auf diesem Host nicht Teil des Nachweises. Die umgestellte lokale Instanz nutzt die vorhandenen Windmill-Binaries und dauerhaften Workerprozesse. Betriebsdetails und Testbefehle stehen in der [README](../README.md).
