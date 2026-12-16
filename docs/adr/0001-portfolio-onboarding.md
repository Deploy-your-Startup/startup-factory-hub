# ADR 0001 · When a startup counts as connected in the Hub

Accepted on 11 December 2026.

## Context

After `startup factory register`, the portfolio contained a Git entry. The playbook import drew a hall with nine stations from it. “Your Factories” stayed empty because Windmill had stored neither a project with a Git revision nor a factory linked to it.

## Decision

`projects.yaml` describes the desired startups. Windmill stores the actual repository connections. For each entry, successful onboarding requires a readable Git repository, the resolved commit, a persisted project and a factory that refers to its ID. After writing, the onboarding command reads this link again and then publishes the portfolio view. Repeating it keeps the factory ID, check commands and orders.

The campus counter uses the same active factory records as the navigation. A mere playbook preview carries the note “Connect repository”. Anyone registering the factory through the CLI must be able to notice an error when it is taken over into a connected Hub, and repeat the operation.

## Acceptance

In a fresh browser, open the sidebar, select the saved factory and open a new order. The form must name the factory and its connected project. Repeat the process after onboarding again and compare the IDs. A missing model provider is shown separately. An opened form without a model call is sufficient for this check.

For local tests, an existing checkout may serve as the source if its GitHub origin matches the registry and the workers can read it at the same path with write protection. This keeps the test independent of a personal GitHub token.
