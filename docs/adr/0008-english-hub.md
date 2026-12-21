# ADR 0008 · The Factory Hub is in English

Accepted on 16 December 2026. Replaces the German interface vocabulary in
[ADR 0002](0002-factory-hub.md).

## Context

Code, contracts and releases of the Deploy Your Startup tooling were already in
English. The Hub's interface, messages, prompts and documentation were in
German. Anyone using the Hub without knowing German could not operate it.

## Decision

**Everything the Hub ships is written in English.** This covers:

- interface text, accessibility labels, error messages and CLI output,
- prompts, built-in station instructions and generated plans, reviews and reports,
- `factory.yaml` defaults, documentation, ADRs, demos, code comments and tests,
- commit messages, pull requests, release titles and release notes.

Dates and numbers in the interface use the `en-GB` format. The vocabulary in
ADR 0002 applies. There is one language and no translation layer. Supporting
further languages needs a new decision.
[ADR 0012](0012-owner-language.md) lets agents answer in the owner's language.

## Exceptions

- **User content keeps its language.** Orders, answers, project files, names and
  startup-specific instructions are shown as written.
- **Saved data is not rewritten.** Existing runs, configurations and reports keep
  their German text. A startup's own `factory.yaml` changes only when its owner
  edits it.
- **Existing links and data stay valid.** The URL parameters `fabrik`, `linie`,
  `lauf` and `schritt`, their values, stored data keys and the file name
  `original-fabrik.html` are identifiers. New identifiers are in English.
- **Earlier input is still understood.** Sprowi accepts the previous German
  commands, and idea cards with the heading `## Ziel` are read like `## Target`.
- Synthetic test data may contain German proper names.

## Verification

`tests/native/test_english.py` scans shipped text for common German words and
umlauts and lists the permitted exceptions. It is a safety net and does not
replace reading the changed text in review.
