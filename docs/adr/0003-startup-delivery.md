# ADR 0003 · Jedes Startup bestimmt die Auslieferung seiner Produktionslinien

Entscheidung vom 13. Dezember 2026. Gilt für neue Versuche.
Die Begriffe folgen [ADR 0002](0002-factory-hub.md).
Die Vererbung aus Portfolio und Hub-Einstellungen wurde durch
[ADR 0005](0005-process-files-in-git.md) ersetzt: jedes Startup besitzt
seine unabhängige Prozessdatei.

## Anlass

Ein Auftrag kann mit einer Antwort, einer lokal prüfbaren Codeänderung,
einem entfernten Branch oder einem Pull Request enden. Wer einen Ablauf für
mehrere Startups wiederverwendet, soll dafür keine projektspezifischen Varianten
des Hub-Codes pflegen müssen.

Bisher schreibt der Hub Planungsunterlagen, Stationsberichte und einen Patch in
die interne Git-Historie des Laufs. Aus dieser Historie entsteht auch der
Ergebnisbranch. So gelangen interne Unterlagen ins Zielrepository, selbst wenn
dort ausführbare Tests die einzige fachliche Spezifikation sein sollen.

## Entscheidung

**Jedes Startup bestimmt pro Produktionslinie, welches Ergebnis es braucht und
ob es das Ergebnis veröffentlichen will.** Der Hub bietet sinnvolle Vorgaben.
Ein automatischer Draft-PR bleibt die Vorgabe für die GitHub-Standardlinie
für Features. Andere Linien müssen diesen Ablauf nicht übernehmen.

| Gewünschtes Ende | Ergebnis im Hub | Externe Aktion |
| --- | --- | --- |
| Abschluss ohne Auslieferung, etwa für eine Analyse | Antwort und Nachweise im Lauf | Keine. Die Linie endet ohne Auslieferungsstation und ohne Ergebnisbranch. |
| Lokaler Code, etwa für eine manuelle Prüfung | Geprüfter lokaler Branch | Keine. Die Linie enthält keine Veröffentlichung. |
| Branch | Geprüfter Commit und Branch | Nur den Branch übertragen. |
| Pull Request | Geprüfter Commit und PR-Link | Branch übertragen und PR gegen den gewählten Zielbranch öffnen. |

Nur bei den beiden externen Varianten entscheidet das Startup zusätzlich,
ob die Veröffentlichung automatisch oder auf ausdrückliche Anforderung erfolgt.
Eine manuelle Veröffentlichung bleibt eine verfügbare Aktion. Bei abgeschalteter
Veröffentlichung fehlt diese Aktion ganz. Ein PR löst keinen automatischen Merge aus.

### Wer entscheidet?

- Der Hub liefert Vorgaben, das Portfolio kann sie in seiner `factory.yaml`
  ändern. Die `factory.yaml` des Startups hat für explizit gesetzte Werte
  Vorrang. Fehlende Werte erben die Vorgaben. Eine fehlende Angabe schaltet
  die Veröffentlichung daher nicht aus.
- Der Designer zeigt vor dem Start die wirksame Auswahl.
  Abweichende Linienvorgaben im Hub greifen nach den Portfolio-Vorgaben.
  Explizite Startup-Werte haben auch dann Vorrang. Ein im Startup
  deaktivierter Push oder PR bleibt damit deaktiviert.
- Der Hub hält die wirksame Konfiguration für den Lauf fest. Designer,
  Windmill und Ergebnisansicht verwenden dieselbe Entscheidung. Ein späteres
  Update aktiviert keine Veröffentlichung für einen alten Lauf.
- Eine ausgelassene Station erzeugt weder einen Windmill-Job noch eine
  Attrappe im Designer. Auch der Abschluss oder ein Wiederholungsversuch
  darf sie nicht indirekt ausführen. Lokale Läufe benötigen dafür keine
  GitHub-Schreibrechte.

### Was gehört in einen ausgelieferten Branch?

Die Factory hält ihre Arbeitsgeschichte und Nachweise intern. Für jeden
Ergebnisbranch erstellt sie aus dem festgehaltenen Basiscommit und den
zulässigen Projektänderungen eine eigene Historie. Interne Stationsberichte,
Zwischencommits und Patchkopien bleiben im Hub. Ein nachträglicher Löschcommit
würde sie in der veröffentlichten Historie belassen.

Vom Hub erzeugte Planungsentwürfe bleiben standardmäßig intern. Ein Startup
kann sie ausdrücklich als Projektdokumentation übernehmen, soweit seine
Repository-Regeln das erlauben. Die Factory unterscheidet dabei Herkunft und
Zweck der Dateien. Sie löscht keine vorhandenen Projektdateien pauschal anhand
eines Verzeichnisnamens wie `openspec/`.

Der Hub prüft den endgültigen Diff gegen die erlaubten Pfade und führt die
verbindlichen Projektprüfungen am auszuliefernden Stand aus. Nur der geprüfte
Commit darf übertragen werden. Das gilt auch bei manueller Veröffentlichung.
Diese Garantien gehören zur Branch-Erstellung und erfordern keine zusätzliche
KI-Station. Das Weglassen einer Veröffentlichung umgeht keine Projektprüfung.

Scheitert die Übertragung, bleibt das geprüfte Ergebnis erhalten. Eine
Wiederholung verwendet denselben Commit und prüft bereits angelegte Branches
und PRs. Bei abweichendem Stand hält sie an. Eine fehlende Berechtigung führt
zu einer sichtbaren Fehlermeldung, nie zu einer anderen Veröffentlichungsart.

## Folgen für den Harness

Die [Hub-Konfiguration](../../factory.yaml) enthält die gemeinsamen Vorgaben.
Jedes Startup wählt über [seine Konfiguration](../../README.md#veröffentlichung-konfigurieren)
die Auslieferung, die Darstellung im PR und den Umgang mit seinem Plan.
`startup-interface.yaml` stellt ausführbare Prüfkommandos und benannte
Projektressourcen bereit. Der Hub kennt die Bedeutung dieser Schnittstellen,
aber keine Liste bestimmter Startups, Frameworks, Produktaufgaben oder Run-IDs.

Die Prüfung eines sauberen Commits benötigt einen eigenen Checkout. Dieser
Aufwand verhindert, dass die Tests von internen Dateien abhängen oder ein
anderer Stand im PR landet. Bei einem neuen Versuch nach einer Änderung der
Veröffentlichung können bereits umgesetzte Änderungen mit unveränderter
Freigabe erneut geprüft werden. Der frühere Lauf bleibt nachvollziehbar.

Ein globaler Bereinigungsschritt per KI wäre fehleranfällig. Deshalb prüft der
Hub den Pfadumfang und die Commit-Identität deterministisch. Projektpolitik
bleibt konfigurierbar. Die Grenzen der Schreibrechte und die Trennung von
internen Nachweisen und auszuliefernden Dateien gelten für alle Startups.
