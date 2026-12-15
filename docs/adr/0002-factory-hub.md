# ADR 0002 · Factory Hub, Fabrik und Produktionslinien

Angenommen am 12. Dezember 2026. Diese Entscheidung legt das Vokabular für
die Oberfläche, Sprowi, die Navigation und die Bedienungsanleitungen fest.
Sie präzisiert die Begriffe aus [ADR 0001](0001-portfolio-onboarding.md).

## Entscheidung

Es gibt zwei Orte. Im **Factory Hub** finde ich alle Projekte. In einer
**Fabrik** sehe ich, wie ein Projekt arbeitet und welche Aufträge offen sind.

| Begriff | Bedeutung |
| --- | --- |
| Factory Hub | Eine zoombare Übersicht mit unabhängig platzierbaren Fabriken. |
| Fabrik | Der gemeinsame Einstieg in die Produktionslinien und Läufe eines Projekts. |
| Produktionslinie | Ein konfigurierter Ablauf innerhalb der Fabrik. Im Kontext genügt „Linie“. |
| Station | Ein einzelner Arbeitsschritt auf der Linie, etwa Planreview oder Freigabe. |
| Auftrag | Das Ziel, das jemand in der Fabrik bearbeiten lässt. |
| Lauf | Ein Versuch, den Auftrag mit einem bestimmten Stand der Linie auszuführen. |

„Halle“, „Hall“ und „Strecke“ entfallen als sichtbare Navigationsbegriffe.
„Startup Factory“ bleibt der Produktname. In der deutschen Bedienoberfläche
heißen einzelne Projekte „Fabrik“ und in der Mehrzahl „Fabriken“.

## Warum

Ein Projekt konnte bisher je nach Einstieg als Gebäude, als Konfiguration
oder als letzter Auftrag erscheinen. Bei mehreren parallelen Aufträgen blieb
unklar, welcher davon geöffnet würde. Die Fabrik ist die gemeinsame Klammer.
Ihre Linien beschreiben die Arbeit. Ihre Läufe zeigen den Fortschritt.

## Folgen für die Bedienung

- Die Fabrik zeigt die tatsächlich verfügbaren Linien. Die **Standardlinie**
  wird im Designer bearbeitet. Die **Portfoliolinie** stammt aus dem importierten
  Projekt. Die Ideenlinie der Ideenwerkstatt gehört zur projektübergreifenden
  Arbeit im Hub. Zusätzliche Stationen bilden noch keine neue Linie.
- Bei mehreren Läufen erscheint die Auswahl „Du bist dran“, „In Arbeit“ und
  „Verlauf“. Frühere Versuche bleiben erreichbar. Pro Auftrag zählt nur der
  jüngste Versuch als offen. Ein einzelner aktueller Lauf behält seinen
  direkten Einstieg. Ohne Lauf und mit zwei Linien öffnet sich die Linienwahl.
- Eine wartende Entscheidung und parallel laufende Arbeit können dieselbe
  Fabrik in beiden Filtern anzeigen. Auf dem Board steht sie nur einmal.
- Das Board bleibt frei verschiebbar. Förderbänder, Abzweige und Nacharbeit
  gehören zur jeweiligen Produktionslinie. Zwischen Fabriken gibt es keine
  Verbindungen.
- Das Gelände zeigt dieselben Fabriken auf einer durchgehenden Fläche.
  So bleiben auch bei vielen Projekten die Wege für Sprowis Rundgang sichtbar.
  Beide Ansichten verwenden dieselben Zoomgesten. Auf dem Gelände bewegt
  Ziehen immer die Ansicht, damit die Anordnung auf dem Board erhalten bleibt.
  Sprowi folgt seinem Standort beim Verschieben und Zoomen ohne Verzögerung.
  Auf dem Gelände und beim Fabrikbesuch auf dem Board bleibt seine Größe
  proportional zur Fabrikgrafik. Nur am Bedienfeld außerhalb des Boards
  behält er seine feste Größe. Am Rand bleibt er auf derselben Fabrikseite.
- Die [AI-Factory-Seite](https://deploy-your-startup.com/ai-factory/) ist
  die gestalterische Referenz. Der Hub übernimmt die Originalzeichnung
  und Farben der Fabrik (`miniFactory`) und ihrer Linien (`renderHallScene`).
  Dachform, Schornsteine und Fassade bleiben einheitlich. Zusätzliche Aufbauten
  entfallen. Die Linienvorschau zeigt die tatsächlichen Stationen. Statuslampen
  und Arbeitssignale folgen ausschließlich echten Ausführungsdaten.

## Adressen und bestehende Links

Der Hub liegt auf `/`. Die Fabrik hat eine Adresse mit `?fabrik=<id>`.
`view=runs` zeigt die Linien und Läufe, `view=design` den Designer und
`view=order` den neuen Auftrag. Importierte Linien sind über
`?fabrik=<projekt>&linie=portfolio` erreichbar. Bestehende Lauf- und
Berichtslinks bleiben gültig.

Alte `?hall=`-, `?factory=`- und Fragmentlinks werden beim Öffnen ersetzt.
Das erzeugt keinen zusätzlichen Schritt im Browserverlauf. Technische
Datenschlüssel, gespeicherte Anordnungen und Windmill-Schnittstellen bleiben
kompatibel.

## Überprüfung

[Board und alte Lesezeichen](../../tests/board-browser.cjs),
[Gelände, Zoom und Rundgang](../../tests/campus-browser.cjs),
[Übereinstimmung von Konfiguration, Plan, Linienkarten und Zähler](../../tests/factory-floor-browser.cjs),
[Linienwahl und parallele Aufträge](../../tests/factory-runs-browser.cjs)
und [Sprowi](../../tests/sprowi-browser.cjs) prüfen die Übergänge und Begriffe
in der laufenden Oberfläche.
