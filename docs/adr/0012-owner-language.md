# ADR 0012 · Agents use the owner's language

Accepted on 21 December 2026. Extends [ADR 0008](0008-english-hub.md) and
[ADR 0011](0011-project-lines.md).

## Context

The Hub's base prompt required English summaries and questions. An owner who
works in German had to repeat a language rule in every station, and the base
prompt still contradicted it. The language of a conversation with the owner is
the startup's choice.

## Decision

A startup sets `language` once at the top of `factory.yaml`, by its English name.

- It applies to **everything agents write for the owner** in every line:
  summaries, findings, questions, options, replies and planning documents. The
  factory chat follows it.
- The Hub adds the rule after the station's instructions, refinement and
  skills. It overrides an earlier instruction to use English. A station cannot choose another language.
- **The Hub itself stays English.** Interface text, prompts, JSON keys, status
  values, IDs and required heading forms do not change. There is no translation
  layer.
- Code, commits, pull requests and product text follow the repository's rules.
- Without `language`, the instructions stay as before and agents use English.
- An order pins the language with its graph. Running orders do not change.

Files that still use `extends: hub` must be replaced by a complete workflow
before they can set a language.

## Limits

This is an instruction to a model. The Hub does not detect or correct a reply in
another language. Idea research and the product experiment do not read this
setting yet.
