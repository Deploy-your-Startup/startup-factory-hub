# Windmill binary for Startup Factory Hub

The package `ghcr.io/deploy-your-startup/windmill-oss` contains the Linux
Windmill executable and notices for arm64 and amd64. Windmill Labs, Inc.
licenses this source build without the enterprise feature under the
[GNU Affero General Public License, version 3](https://github.com/windmill-labs/windmill/blob/b809c0bffb5356d8b3554f96725aa12c6f855c25/LICENSE-AGPL).
It comes without warranty. Dependencies retain their original licenses.
See [Windmill's licensing terms](https://github.com/windmill-labs/windmill/blob/b809c0bffb5356d8b3554f96725aa12c6f855c25/LICENSE)
and the copies of the licenses, copyright notices and dependency notices in
`/usr/share/doc/windmill/` in each image.

## Corresponding source and installation

- [Upstream source at v1.910.0](https://github.com/windmill-labs/windmill/tree/b809c0bffb5356d8b3554f96725aa12c6f855c25)
  ([download source](https://github.com/windmill-labs/windmill/archive/b809c0bffb5356d8b3554f96725aa12c6f855c25.tar.gz)).
  The build uses the unmodified backend, with default features disabled and
  `deno_core` and `quickjs` selected. The [Cargo lockfile](https://github.com/windmill-labs/windmill/blob/b809c0bffb5356d8b3554f96725aa12c6f855c25/backend/Cargo.lock)
  identifies dependency versions, checksums and Git revisions.
- [Build scripts and installation files](https://github.com/Deploy-your-Startup/startup-factory-hub).
  For each image, the tag suffix and the OCI revision label identify the exact
  Hub commit. Download that revision from GitHub or follow the commands below.
  These sources are freely accessible without a registry account.

Replace REVISION with the full Hub commit after `1.910.0-` in the image tag.
Use a Linux Docker builder for the desired architecture.

```sh
git clone https://github.com/Deploy-your-Startup/startup-factory-hub.git
cd startup-factory-hub
git checkout --detach REVISION
docker build -f Windmill.Dockerfile --target distribution -t local-windmill-oss .
```

The [Dockerfile](Windmill.Dockerfile) checks the source commit, builds with
Cargo and checks the executable version. The [notice collector](scripts/windmill-notices.py)
runs in the build environment. The image is a source for Docker COPY. Install
`/usr/local/bin/windmill` and `/usr/share/doc/windmill/` together into a Debian
Bookworm runtime with bash, ca-certificates, curl, jq, libssl3, libxmlsec1-openssl
and procps. The same procedure works for a locally modified source build.

When publishing a revision, keep this source information next to the download,
check availability of the matching sources and retain them for recipients.
