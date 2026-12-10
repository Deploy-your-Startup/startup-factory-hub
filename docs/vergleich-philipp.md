# Startup Factory: Vergleich mit Philipps Konzept

Stand der Prüfung: 7. Dezember 2026. Verglichen wurden die veröffentlichte Website, die tatsächlichen Änderungen der beiden PRs und der lokale Windmill-PoC. Die Kubernetes- und CLI-Tests aus den PR-Beschreibungen wurden hier nicht erneut ausgeführt.

## Ergebnis

Die Vision passt gut zusammen: Eine versionierte Produktionslinie führt von einem Auftrag über Planung, menschliche Freigabe, Umsetzung, Prüfungen und unabhängiges Review zu einem Ergebnis. Jobs geben ihre Ergebnisse explizit weiter. Nacharbeit ist begrenzt. Der Mensch entscheidet über die Übernahme.

Die Website ist eine interaktive Darstellung dieser Vision. Ihre Beispielbesuche und Messreihen sind ausdrücklich erfunden; die Browsersteuerung zeigt einen Beispielablauf. Unser PoC führt dagegen echte Jobs über Windmill aus und erzeugt echte Git-Commits, hat aber einen engeren Funktionsumfang. Die beiden verlinkten PRs liefern vor allem Betriebs- und Zugangsbausteine. Sie sind nicht die Implementierung sämtlicher Funktionen der Website.

## Was übereinstimmt und was fehlt

| Thema | Philipps Website / Konzept | Unser PoC | Einordnung |
|---|---|---|---|
| Produktionslinie | `factory.yaml` mit Workflows, benannten Implementierungen (`uses`), Stationen, Übergängen und Artefakten | `factory.yaml` mit zehn Stationen, `kind`, `next` und Limits; konkrete Jobs im Python-Runner | Gleiche Grundidee, unterschiedliche und derzeit nicht austauschbare Schemas. |
| Vorbereitung | `feature.prepare` prüft und fixiert vorhandenen Brief und Szenarien | `specify` lässt einen Agenten die Spezifikation schreiben | Inhaltlich verwandt, aber unterschiedliche Verantwortung. Eine Vorprüfung darf nicht einfach die Spezifikation ersetzen. |
| Planreview | Befunde gehen mit dem Brief zur menschlichen Freigabe | `revise` geht zunächst zurück zur Spezifikation; Rückfragen warten auf den Menschen | Die gewünschte Rücksprungregel muss bei einer Integration ausdrücklich festgelegt werden. |
| Menschliche Freigabe | Vor dem Bau verpflichtend | An den freigegebenen Git-Stand gebunden | Gute Übereinstimmung. |
| Implementierung und Checks | Saubere Kopie, Kandidatenpatch, feste Prüfkommandos | Eigener Docker-Container und Checkout je automatischer Station; Git-Übergabe | Praktische Grundlage ist bereits vorhanden. Kubernetes Jobs fehlen im PoC. |
| Nachweise | Jedes Akzeptanzszenario benötigt einen tatsächlich ausgeführten, bestandenen Test | Kommandos, Exitcodes, Logs, Plan und Review | Ein grünes Kommando belegt noch keine vollständige Szenarioabdeckung. Strukturierte Testberichte und Zuordnung fehlen. |
| Nacharbeit | Deterministischer Schritt gibt Befunde zurück und zählt Runden | Eigene KI-Station formuliert Reparaturhinweise; Übergänge und Limit im Coordinator | Gleiche Schleife, anderer Jobtyp. Nicht nur umbenennen. |
| Startup-Schnittstelle | `startup-interface.yaml`: benannte Aktionen, Reports, Ressourcen, Skills und Regeln aus einem fixierten Commit | Repository-Dialog mit Prüfkommandos, erlaubten Pfaden und Runner-Image; automatische Erkennung einiger Kommandos | Wichtigster nächster Vertrag für die Integration. Der PoC liest die Datei noch nicht. |
| Modelle und Connectoren | Engine, Modell, Anweisungen und Skills je Station | Eine ausgewählte Modellverbindung je Lauf, bei Laufstart eingefroren; Git und lokaler Thread | Keine Modelle je Station, Slack-Anbindung oder CI-Trigger. |
| Einblick | Eingänge, innere Schritte, Ausgänge und wiederholte Besuche; Tokens und Kosten | Besuchsverlauf, Eingangs-/Ausgangscommit, Stationsresultat, Containerlogs, Dateien, Diff und Dauer | Die neue UI zeigt diese echten Daten. Modellinteraktionen, Skill-Lesezugriffe und Kosten werden noch nicht vollständig erfasst. |
| Einstellungen und Versuchsreihen | Einzelne Einstellungen vergleichen, Budget, Kosten pro geprüftem Patch | Zeit-, Turn- und Wiederholungsgrenzen; keine Kostenbudgets oder Versuchsreihen | Die Website-Regler sind kein Beleg dafür, dass unser Backend diese Regeln umsetzt. |
| Ergebnis | Geprüfter Patch; PR und Merge durch den Menschen | Geprüfter Ergebnisbranch; Übertragung nach Klick; kein automatischer PR, Merge oder Deploy | Sehr ähnlich. Die Zielkonvention für Patch, Branch und PR sollte vereinheitlicht werden. |
| Portfolio | Eine Halle je Startup, gemeinsame Übersicht | Mehrere Repository-Einträge möglich, jeweils ein ausgewählter Lauf; keine Portfolio-Registry-Anbindung | `projects.yaml` und Arbeitsplätze aus dem Template sind sinnvolle Anknüpfungspunkte. |

## PR 57: dauerhafte Arbeitsplätze auf Kubernetes

[Startup Factory Template #57](https://github.com/Deploy-your-Startup/startup-factory-template/pull/57), geprüft bei `2eb054636181738178dba5bb5994fde47efd1370`, offen und mit **DO NOT MERGE** markiert.

Die Änderungen enthalten ein gepinntes ARM64-/AMD64-Image mit T3 Code, Codex und Factory-Werkzeugen. Jeder Arbeitsplatz bekommt einen eigenen Namespace, Service Account, persistenten Home-Speicher und Browser-Pairing. Optionale Komponenten binden gesonderte GitHub- und Kubernetes-Identitäten ein. Der Factory-Arbeitsplatz darf die vom Eigentümer autorisierten Startups erreichen; ein Startup-Arbeitsplatz soll nur seine eigenen Ressourcen erreichen. Alle Threads desselben T3-Servers teilen dessen Rechte.

In `registry.sh` wird außerdem geprüft, ob ein übergebener Checkout wirklich dem registrierten Repository entspricht. Diese Prüfung wird für Coding-Sandbox, Clusterstatus und Sprowi wiederverwendet.

**Abgrenzung:** Ein dauerhaftes T3-Deployment ist ein interaktiver Arbeitsplatz, kein frischer Kubernetes Job für jede Station. Für unsere Anforderung braucht die Ausführungsebene weiterhin kurzlebige Jobs mit gezielt bereitgestelltem Code und eingeschränkten Zugängen. T3 kann den menschlichen Arbeitsbereich ergänzen, ersetzt aber weder den Ablaufvertrag noch Windmills Jobqueue automatisch.

Die PR-Beschreibung berichtet von realen Tests zweier getrennter Identitäten in zwei Namespaces eines K3s-Clusters, Image-Builds beider Architekturen und persistenter T3/Codex-Kommunikation. Cross-Cluster-Zugriff und eine Repository-begrenzte GitHub-Installation sind dort ausdrücklich nicht als live nachgewiesen beschrieben.

## PR 148: Zugriffsumfang klar benennen

[CLI #148](https://github.com/Deploy-your-Startup/cli/pull/148), geprüft bei `1eb663adad3b7213bc5d8935c96d77e6e58c6d78`, offen und mit **DO NOT MERGE** markiert.

Der PR passt README, installierbare Agenten-Anweisungen, CLI-Hilfe, Erfolgsmeldungen und zugehörige Tests an. Er erklärt Factory-Sessions mit Portfoliozugang und getrennte Startup-Sessions. `startup cluster connect` und `startup ansible kubeconfig` werden korrekt als Zugänge mit Clusteradministratorrechten bezeichnet. Ein voreingestellter Namespace beschränkt diese Rechte nicht.

**Abgrenzung:** Dieser PR führt keinen Workflow-Runner und keine automatische Rechtevergabe ein. Er klärt die vorhandenen Zugänge und die notwendige Trennung. Das passt zu unserer Vision, ist aber keine fertige Connector-Schicht.

## Empfohlene gemeinsame Architektur

1. **Ein Ablaufvertrag:** Das Factory-Schema und die Startup-Schnittstelle aus Philipps Ansatz als gemeinsame Zielverträge prüfen. Unsere zehn Stationen ausdrücklich darauf abbilden, einschließlich Spezifikation und Rückmeldung. Nicht zwei unabhängige Ablaufdefinitionen pflegen.
2. **Eine Instanz entscheidet über Übergänge:** Falls der gemeinsame Factory-Runner Freigaben, Artefakttypen, Budgets und Schleifen bereits implementiert, diesen integrieren. Windmill übernimmt die Ausführungsaufträge und Rückmeldungen. Unser bisheriger Coordinator darf dann nicht parallel andere Übergangsregeln durchsetzen.
3. **Zwei Lebensdauern:** Dauerhafte Arbeitsplätze für Mensch und Agent nach PR 57; kurzlebige Container beziehungsweise Kubernetes Jobs für die automatischen Stationsbesuche. Persistenter Chat und isolierter Produktionsschritt erfüllen unterschiedliche Zwecke.
4. **Gezielte Verbindungen:** Repository-Zugang für Checkout und Übergabe, Modellzugang über die Vermittlungsschicht, weitere Tools als ausdrücklich konfigurierte Aktionen. Administrative Identitäten bleiben im Eigentümerbereich.
5. **Ein gemeinsames Ereignisformat:** Pro Besuch Eingangs- und Ausgangsartefakte mit Commit/Hash, ausgeführte Aktionen, Resultat, Dauer, Modellkonfiguration und tatsächlich gemessene Nutzung. Fehlende Messwerte heißen unbekannt, nicht null Euro.
6. **UI liest echte Zustände:** Gemeinsamer Hallen-Renderer, YAML und Projektvertrag daneben, Besuchsdetails darunter. Ein Regler wird erst aktiv, wenn Runner und Validierung seine Wirkung tatsächlich unterstützen.

## In diesem PoC umgesetzt

- Derselbe Hallen- und Raketen-Renderer wie auf der Website, an die zehn echten Stationen und Zustände unseres Runners angeschlossen.
- Stationen und Modellzugang links, Halle in der Mitte, aktive YAML rechts. Bei einem ausgewählten Lauf stammt die Anzeige aus dessen gespeicherter Konfiguration.
- Projektanbindung mit tatsächlichem Repository, Ausgangsstand und Prüfkommandos.
- Auswahl einzelner Stationsbesuche einschließlich früherer Nacharbeitsrunden; dazu Eingangs-/Ausgangscommit, Ergebnis und Jobausgabe.
- Tatsächlich gespeichertes Modell und gemessene Besuchsdauer. Tokens und Kosten werden als nicht erfasst ausgewiesen.
- Ursprüngliche Fabrikgrafik als separate Referenzansicht erhalten.

Es wurden keine PRs gemergt, keine Cluster geändert und kein GeldSpur-Feature gestartet. Die Oberfläche migriert den Backend-Vertrag nicht auf Philipps Schema. Das ist der nächste Integrationsschritt, keine reine Designänderung.

## Quellen

- [Veröffentlichte Factory-Seite](https://deploy-your-startup.com/ai-factory/)
- [Website-Quellstand](https://github.com/Deploy-your-Startup/deploy-your-startup-website/tree/260a5202d42e780a026c09862b074a9f8dee7eb0/frontend/src/factory): insbesondere `line.ts` (Beispielablauf), `hall.mjs`, `rocket.mjs`; die Darstellungen zu Beobachtbarkeit und Versuchsreihen kennzeichnet die Seite als Beispiele.
- [PR 57: Änderungen](https://github.com/Deploy-your-Startup/startup-factory-template/pull/57/files)
- [PR 148: Änderungen](https://github.com/Deploy-your-Startup/cli/pull/148/files)
- Lokaler PoC: `factory.yaml`, `app/core.py`, `app/server.py`, `app/step.py` und `static/`.
