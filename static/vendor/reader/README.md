# Local plan reader dependencies

Built with `npm ci --ignore-scripts && npm run build:reader` from exact versions in package-lock.json:

- @recogito/text-annotator 4.4.0: text selection, anchoring and highlighting. BSD-3-Clause. https://github.com/recogito/text-annotator
- marked 18.4.0: Markdown rendering. MIT. https://github.com/markedjs/marked
- DOMPurify 3.5.1: sanitizes rendered Markdown. MPL-2.0 OR Apache-2.0. https://github.com/cure53/DOMPurify

All code is served locally, with no external CDN or hosted annotation service. The minified JS bundle is approximately 150 kB uncompressed. The build scopes upstream global CSS rules to the reader. `recogito.LICENSE` is retained from the upstream repository because its npm tarball does not include that file; other packaged licenses are in THIRD-PARTY-NOTICES.txt.

Plannotator's published source offers React/TypeScript UI components with workspace dependencies, rather than a small framework-independent drop-in viewer. This app uses Recogito for annotation interaction and its existing authenticated review action for submitting feedback. It does not launch a separate Plannotator server.
