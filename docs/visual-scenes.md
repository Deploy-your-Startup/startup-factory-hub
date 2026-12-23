# AI chooses the images for a pull request

The startup provides a browser test with a capture helper once. During
implementation, the AI uses the order and the change to choose the important
states, screen sizes and test data. For this it writes a small test to a project
path that has already been approved. The Factory gives the AI no new write
permissions for it.

In `factory-interface.yaml`, the project defines the command, the output directory
and the guide for the test. This example assumes a test driver of your own.

```yaml
version: 1
actions:
  checks.visual:
    argv: [bash, tests/visual.sh]
    evidence:
      ai:
        directory: tests/review-images
        guide: >-
          Replace tests/review.ts with a Playwright test for the changed journey.
          Use await capture(page, id, title) once per scene on each revision.
          Use deterministic demo data. For nonvisual changes write only
          // no-ui: followed by the reason.
```

In `factory.yaml`, the startup extends the existing checks under
`workflows.feature.stations.verify.checks`, for example
`[checks.local, checks.visual]`. The last check station supports one visual check.
Fixed pairs with `evidence.screenshots` remain valid. Without a selected action,
the process is unchanged.

## What the test driver must deliver

1. Check that the scenario belongs to the current order. Do not use an old script
   for the next order. For the squashed delivery commit, `HEAD^` is the base.
2. Start both versions in isolation with the same synthetic data. Play through the
   scenario on both. For a new page, the before image shows the previous entry
   point. Do not use private user data or credentials.
3. Create the output directory, which must not exist beforehand and is ignored by
   Git. Write a UTF-8 file `scenes.json` of up to 16 KiB, e.g.
   `[{"id":"empty-search","title":"No matches on the phone"}]`.
   Place `empty-search-before.png` and `empty-search-after.png` next to it.
   The limits are 1 to 6 unique IDs made of a–z, 0–9 and hyphens (48 characters at
   most), titles of up to 100 characters, equal dimensions per pair, at most 5 MiB
   per PNG and 20 MiB in total. File paths are derived from the contract and the ID.
4. A change without a visible effect needs an explicit reason instead, such as
   `{"no_ui":"Only a database index was added"}`. The test driver should reject
   this exception for changes to interfaces. Missing evidence and empty lists make
   the check fail.

The Hub checks the files and binds their hashes to the checked commit. For PRs it
needs write access to a separate private repository (`evidence_repo` in the
portfolio). A project of another organization can name its own `evidence_repo` in its
registry entry. Anyone who should see the images needs read access there. The
selection can be inspected in the review. The check assesses neither the design
nor whether the scenes cover the requirements completely.
