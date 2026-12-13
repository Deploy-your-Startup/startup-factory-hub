# Ein Produktexperiment in der Fabrik durchführen

In der Fabrikübersicht **Produktexperiment** öffnen. Vereinbare vor dem Start
die Aktion, den Messzeitraum, die Mindestzahl der Versuche und die angestrebte
Anzahl der Versuche mit Aktion. An der ersten Station kannst du ab Messende deine aggregierte
Beobachtung erfassen. Die zweite wertet sie mit
Sprowis Messregel aus. In der dritten Station kannst du eine aktualisierte
Beobachtung auswerten, das Experiment abbrechen oder bei einem auswertbaren
Ergebnis entscheiden, mit dem Produkt weiterzumachen. Auch ein verfehltes Ziel
ist auswertbar. Der Lauf hält die Entscheidung und jeden Besuch fest.

## Lokale Vorführung

Mit der Python-Umgebung aus dem [Hub-README](../README.md#prüfen), Node und
lokalen Windmill-, Worker- und Postgres-Images starten. Die vorhandenen Hub-Images
können verwendet werden. Die Variablen `EXPERIMENT_WINDMILL_IMAGE` und
`EXPERIMENT_WORKER_IMAGE` wählen andere lokal vorhandene kompatible Images. Bei einer Überschneidung
im lokalen Docker-Netz kann `EXPERIMENT_DEMO_SUBNET` ein freies Subnetz wählen.

```sh
.venv/bin/python scripts/start-experiment-demo.py
```

Der Aufruf installiert im privaten lokalen Compose-Projekt `factory-engine-e`
den Workspace `engine-e-demo`. Er legt die **Suchfabrik · Experiment** an,
falls sie fehlt, und öffnet einen lokalen Hub-Proxy auf Port 18952. Rufe die
ausgegebene Adresse auf. Der Einstieg und die synthetischen Eingaben stehen
unter `.local/demo/experiment.json`. Das Setup lässt sich erneut aufrufen
und bewahrt bereits erfasste Läufe.

1. Öffne in der Suchfabrik die Produktionslinie **Produktexperiment**.
2. Frage „Öffnet jemand nach erfolgloser Suche beim nächsten Versuch einen
   Treffer?“. Die Aktion ist „Beim nächsten Versuch einen Treffer öffnen“.
   Verwende als Teilnehmende Personen mit einer ersten Suche ohne Treffer
   und beschreibe den zweiten Versuch mit Suchhinweis. Setze Mindestzahl und
   Ziel auf **10** und **3**. Wähle als Messbeginn und Messende gestern und als
   Datenquelle „Synthetisches Suchprotokoll“.
3. Starte das Experiment. Erfasse heute zuerst **2 Versuche und 0 Aktionen**.
   Der Lauf zeigt **Zu wenige Daten**.
4. Erfasse anschließend den aktualisierten Gesamtstand **10 Versuche und
   3 Aktionen**. Der Lauf zeigt **Ziel erreicht**. Wähle **Weitermachen und
   Lauf abschließen**. Beide Messungen bleiben über die Maschine **Messung
   auswerten** als Stationsbesuche sichtbar.
5. Starte für den Abbruch einen weiteren Lauf und wähle **Experiment abbrechen**.

Während der Hub läuft, im zweiten Terminal mit installiertem Playwright und
Chromium ausführen.

```sh
node tests/experiment-browser.cjs
WM_BASE_URL=http://127.0.0.1:18951 .venv/bin/python tests/native/verify_experiment_demo.py --data .local/demo/runtime
```

Der Browsertest ruft die ausgelieferte UI ohne abgefangene Anfragen auf.
Der zweite Aufruf liest die dazugehörigen Jobs, Übergänge und Besuche direkt
aus Windmill. Bilder, Lauf-IDs und Nachweise liegen unter `.local/demo/`.

## Integration mit der gemeinsamen Vorschau

Die Fabrikübersicht `?fabrik=<id>&view=runs` enthält die Standardlinie mit
dem bestehenden Designer- und Coach-Einstieg sowie die Kachel
**Produktexperiment** mit `?fabrik=<id>&view=experiment`. Ein vorhandenes
synthetisches Projekt kann beide Linien in derselben Fabrik zeigen. Nach
Installation der Windmill-Skripte aus dem integrierten Stand:

```sh
WM_BASE_URL=http://127.0.0.1:<port> .venv/bin/python tests/native/prepare_experiment_demo.py \
  --data <runtime> --factory-id <synthetische-fabrik-id> --output .local/demo/experiment.json
EXPERIMENT_DEMO_URL=http://127.0.0.1:<ui-port> node tests/experiment-browser.cjs
WM_BASE_URL=http://127.0.0.1:<port> .venv/bin/python tests/native/verify_experiment_demo.py --data <runtime>
```

Der Browser benötigt den üblichen lokalen Hub-Zugang. Die Befehle verwenden
die zur Laufzeit gehörenden Schlüsseldateien und geben sie nicht aus.

## Verbleibende Kopplungen

- Das Modul `windmill_factory/product_experiment.py` besitzt Liniengraph,
  Produkttypen und Entscheidungsvoraussetzungen. Der Hub teilt den Graphen
  für die Vorschau über `state.experiment_line`. Die Ausführung verwendet
  `execution.start_record_run` und den beim Start gespeicherten Graphen.
  Der Designer und seine Coach-Vorschläge bearbeiten die Standardlinie.
- Die Aktion nutzt die `checks.`-Konvention des Workers für ausführbare Prüfungen.
  Der Produkthandler gibt getypte Beobachtungen als JSON über das bestehende
  Rückmeldungsfeld der menschlichen Station weiter. Die Auswertung läuft
  mit Node als serverseitig registrierte Skriptaktion. Ihre JSON-Ausgabe
  liegt in der Ausgabe des Stationsbesuchs. Die Gate-API bindet die
  Entscheidung mit dem Engine-Digest an den konkreten Besuch.
- Die Messung verwendet die Zählregel, den UTC-Messzeitraum und die
  Stichprobengrenze aus Sprowis gemeinsamem Auswertungsmodul. Die
  Beobachtungen sind manuelle Gesamtstände mit Quelle. Automatische
  Erfassung, personenbezogene Ereignisse und der Import bereits gewählter
  Sprowi-Ideen gehören weiterhin zu eigenen Abläufen.
- Der Experimentlauf verwendet Records und hat Auslieferungsmodus
  `none`. Die zugeordnete Fabrik kann unabhängig davon ein Repository für
  die Standardlinie haben.
