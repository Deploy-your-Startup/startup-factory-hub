# ADR 0005 · Die Fabrik ist eine spielbare isometrische Welt

Angenommen am 15. Dezember 2026. Ergänzt [ADR 0002](0002-factory-hub.md)
und [ADR 0004](0004-factory-engine.md).

## Entscheidung

**Wer eine Fabrik betritt, soll sich wie in einem Aufbauspiel fühlen.**
Die Fabrik hat einen gemeinsamen Boden, räumliche Tiefe und einen erkennbaren
Materialfluss. Wer eine echte Produktionslinie kennt, soll ohne Kenntnis von
Git, YAML oder Windmill den Weg eines Auftrags verfolgen können.

Das gilt für neue Ansichten und für Änderungen an Hub, Gelände, Fabrik,
Produktionslinien, Designer und Laufansicht. Formulare, Prüfprotokolle,
Tabellen und Quelltext bleiben gut lesbare Werkzeuge neben der Spielwelt.

## Verbindliche Stilreferenz

Maßstab ist die [AI Factory von Deploy Your Startup](https://deploy-your-startup.com/ai-factory/).
Übernimm den Blickwinkel der Halle, den matten Anthrazitboden, fast schwarze
Bänder, graue Maschinen mit einfachen Strichsymbolen, warme Fenster und
kleine Beschriftungen in Monospace. Farbe bleibt gezielt für Signale und
Details wie die Rakete reserviert. Vermeide Hochglanz, Glasflächen, Neon
und großflächige Leuchteffekte. Vergleiche die echte Browseransicht mit
der Referenz auch im Leerlauf.

## Gestaltungsregeln

1. **Eine durchgehende Welt.** Die Kamera fährt vom Überblick ins Detail.
   Wege, Bodenmarkierungen, Ladeflächen und die gemeinsame isometrische
   Perspektive machen Größen und Abstände verständlich. Produktionslinien
   liegen räumlich nebeneinander. Ein Stapel Karten, ein Flussdiagramm
   oder horizontale Reihen mit Maschinen-Icons reichen als Fabrikansicht
   nicht aus. Ein isometrisches Raster allein ergibt noch keine Spielwelt.
2. **Die vorhandene Bildsprache weiterbauen.** Nutze die gemeinsamen
   [Fabrikgrafiken](../../static/vendor/dys/README.md), den
   [Linienrenderer](../../static/factory-view.js), die Rakete und die
   [Details des Geländes](../../static/campus-scenery.js). Neue Objekte
   folgen deren Projektion, Licht, Schatten, Maßstab und Materialien.
   Achte auf die Herkunft der gemeinsamen Dateien. Keine zweite Bildwelt
   aus austauschbaren Symbolen daneben stellen.
3. **Die Arbeit ist sichtbar.** Förderbänder zeigen die Richtung, Weichen
   die Entscheidung, Rückwege die Nacharbeit. Bei einer Übergabe muss
   erkennbar sein, welche Linie das Werkstück abgibt, welche es annimmt
   und unter welcher Bedingung. Beschrifte die Weiche in Alltagssprache.
   Stelle menschliche Freigaben als erkennbare Arbeitsplätze dar.
4. **Verspielt und wahrheitsgetreu.** Werkstücke, Figuren, Maschinen,
   Lampen und kleine Umgebungsdetails geben der Fabrik Leben. Ein
   arbeitender Roboter, eine wartende Kiste oder eine gestartete Rakete
   dürfen nur reale Arbeit, Wartezeiten oder Ergebnisse anzeigen.
   Im Leerlauf bleibt die Fabrik erkennbar und ruhig. Zeige Status auch
   durch Form und Text. Erfinde keine Beschäftigung, Übergaben oder Zahlen.
5. **Erkunden und handeln.** Mit Scrollen, Ziehen, Zoom und Tastatur kann
   man sich orientieren. Eine Auswahl an der Maschine öffnet die Station,
   mögliche Ausgänge und passende Aufträge. Listen und direkte Links bleiben
   als schneller Zugang erhalten. Aktualisierungen dürfen den Nutzer beim
   Erkunden weder versetzen noch die Auswahl verlieren lassen. Respektiere
   reduzierte Bewegung und prüfe schmale Touchscreens.

## Was die Welt abbildet

Der Fabrikplan liest die wirksame Konfiguration. Die Laufansicht zeigt die
damals gespeicherte Linie und die tatsächlich getroffenen Entscheidungen.
Eine heute eingezeichnete Weiche beweist keine frühere automatische Übergabe.
Linien ohne Verbindung bleiben eigenständig. Zwischen unabhängigen Fabriken
gibt es keine erfundenen Transportwege.

## Abnahme vor dem Release

- Die echte Ansicht auf Desktop und Mobilgerät öffnen und Screenshots
  prüfen. Sind Maschinen, Abstände und Wege bei normalem Zoom verständlich?
  Verdecken sich Schilder, Texte, Bedienelemente oder ganze Linien?
- Mit Maus, Tastatur und Touch eine Linie finden, eine Station auswählen,
  eine Weiche nachvollziehen und wieder zum Überblick gelangen.
- Einen direkten Abschluss und eine Übergabe an eine zweite Linie prüfen.
  Bei einer wartenden Freigabe den richtigen Auftrag öffnen. Leerlauf und
  reduzierte Bewegung mitprüfen.
- Im PR die geprüften Ansichten und Abweichungen nennen. Ein grüner
  Funktionstest allein belegt die gestalterische Qualität nicht.
