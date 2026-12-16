# Windmill migration – completed

As of 9 December 2026. The local application on port 8787 uses Windmill as its only process and job platform. The former FastAPI server and its scheduler have been stopped and removed from the active application.

## Components replaced

| Before | Now |
|---|---|
| Factory REST API | Interface starts individual authenticated Windmill scripts |
| Python scheduler with `tick` and `transition` | Native Windmill flows with branches and while loops |
| Approval in its own state machine | Native suspend/resume steps with an additional plan digest check |
| Windmill job calls `/internal/execute` | Domain step executed directly in the worker |
| New Docker container per job | Persistent worker, separate Git checkout per process visit |
| SQLite as the Factory database | Windmill resources and secret variables |
| RAM/tmpfs limits per job | Capacity limits of the persistent workers |
| In-memory sign-in attempt | Persisted device code attempt with its own Windmill job |

The existing interface, Git write rules, models, consultations, artifacts and comment views are kept. Process metadata for the display is not a second executable process control. New script installations create immutable code copies and Windmill script versions.

## Relation to the earlier Node error

The earlier job setup set `HOME=/tmp` and mounted `/tmp` as a `noexec` tmpfs. This allowed mise to install an executable Node file under HOME while the kernel still refused to execute it. A reproduced test with a file with execute permissions showed the same error on `noexec` and successful execution on an executable mount. On their own, the original logs of the affected run still prove only `Permission denied (os error 13)`.

The new start path uses a persistent, executable worker HOME and no additional job container. A test checks the execution of a tool from HOME. Other environment errors – missing services, packages, permissions or incorrectly mounted volumes – are not fixed automatically by this. The historical order was not run again and its domain checks are not presented as successful.

## Migration and evidence

1 project, 2 factories, 7 runs and 65 process visits were compared with the old SQLite data by their IDs. The old run that was still waiting is archived; new attempts run only in Windmill. The original SQLite image and the old code are kept as a local fallback copy.

Real Windmill flows were checked with a local model substitute: a successful order with a separate result branch, question/answer, outdated approval, revision, rework, zero rework budget, cancellation and a forbidden file change. The device code sign-in was tested with a local Codex test double over separate jobs. Browser checks cover the native API connection and the existing comment and status functions.

The Compose configuration has been checked; a complete new image build on this host is not part of the evidence. The migrated local instance uses the existing Windmill binaries and persistent worker processes. Operating details and test commands are in the [README](../README.md).
