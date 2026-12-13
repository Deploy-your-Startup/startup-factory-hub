# Prüfnachweise am Stationsbesuch

Die Pflichtprüfung speichert ihre Nachweise in `step.result.checks`. Jeder
Eintrag nennt die Aktions-ID in `action`, den geprüften vollständigen Git-Hash
in `revision`, das Ergebnis in `outcome` und den tatsächlichen Prozesscode
in `exit_code`. Bei einem fehlenden Prozesscode ist der Wert `null`.
`report_status` beschreibt die Auswertung des vereinbarten JUnit-Berichts.
`report_path` ist der relative Vertragspfad, `report` enthält, sofern lesbar,
die Anzahl der Testfälle und der übersprungenen Fälle. Befehlsargumente,
Konsolenausgabe, Testnamen und XML-Texte werden hier nicht gespeichert.
Deklarierte Anzahlen aller und übersprungener Tests müssen zu den
enthaltenen Testfällen passen, auch in verschachtelten Suites.
Bei JUnit-Testfällen mit gültigen Python-Quellkoordinaten können zusätzlich
der relative Git-Pfad, die Quellzeile und ein Digest des Testnamens in
`scenario_sources` stehen. Der Scorer prüft sie vor der Verknüpfung am
tatsächlich geprüften Git-Commit.

Ein Projekt kann für den Scorer an einem JUnit-Testfall explizit eine
freigegebene Szenario-ID hinterlegen:

```xml
<testcase name="empty search">
  <properties>
    <property name="factory.scenario" value="SEARCH-EMPTY"/>
  </properties>
</testcase>
```

Der Worker übernimmt diese Referenz als `scenario_ids` am Aktionseintrag,
wenn der Bericht bestanden wurde und der Testfall ausgeführt wurde. IDs
bestehen aus maximal 64 ASCII-Buchstaben, Ziffern, Punkten, Unterstrichen
oder Bindestrichen und beginnen mit einem Buchstaben oder einer Ziffer.
Je Aktion bleiben die IDs eindeutig und sortiert. Der Scorer kann auf
Besuchs-ID, Aktions-ID, Commit und Szenario-ID verweisen und den Bezug mit
dem freigegebenen Plan abgleichen. Der Bezug allein bewertet die fachliche
Aussagekraft eines Tests noch nicht. Ein Scorer kann keine Übergabe
freigeben.

Die Revision eines Lieferkandidaten weicht vom internen Commit des
Stationsbesuchs ab. Die Übergabe verlangt die vollständige Liste
erfolgreicher Aktionen für den Liefercommit und den aktuellen Prüf- und
Reviewverlauf. Ein früherer Versuch bleibt als eigener Lauf sichtbar.

## Lokal nachstellen

```sh
PYTHONPATH=. .venv/bin/python tests/native/test_verification_evidence.py
node tests/verification-browser.cjs
```

Der erste Befehl erzeugt unter `.local/demo/` temporäre Git-Projekte und
Testdaten aus echten Worker-Besuchen. Der zweite öffnet diese Besuche in
der Hub-Oberfläche und sichert Browser-Ansichten. Beide Befehle verwenden
lokale Testgegenstellen für Modell und Windmill, ohne einen gemeinsamen
Windmill-Workspace oder eine externe Veröffentlichung zu verwenden.

Zum interaktiven Öffnen eines gespeicherten Besuchs, zum Beispiel mit einem
JUnit-Fehler, dient `node tests/verification-browser.cjs --show failed`.
Mit `--show retry` öffnet sich die erfolgreiche Wiederholung.
