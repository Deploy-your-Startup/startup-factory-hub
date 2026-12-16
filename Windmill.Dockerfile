# syntax=docker/dockerfile:1
ARG WINDMILL_DIST=distribution
FROM rust:1.100.1-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
    clang mold cmake python3 libclang-dev libssl-dev libxmlsec1-dev protobuf-compiler \
    && rm -rf /var/lib/apt/lists/*
# v1.910.0. Use the public source and its Cargo.lock for both server and workers.
ADD --keep-git-dir=true --checksum=b809c0bffb5356d8b3554f96725aa12c6f855c25 https://github.com/windmill-labs/windmill.git#v1.910.0 /src
WORKDIR /src/backend
# Bound peak memory when building alongside a local Factory instance.
ENV SQLX_OFFLINE=true CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_PROFILE_RELEASE_OPT_LEVEL=1
# The Factory runs bash scripts and evaluates JavaScript expressions inside flows.
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/usr/local/cargo/git \
    --mount=type=cache,target=/src/backend/target \
    cargo build --config profile.release.package.windmill-api.opt-level=0 \
      --config profile.release.package.windmill-api.codegen-units=256 \
      --config profile.release.package.windmill-api.incremental=false \
      --locked --release --jobs 1 --package windmill --bin windmill \
      --no-default-features --features deno_core,quickjs \
    && install -m 755 target/release/windmill /usr/local/bin/windmill

# Only the executable and redistribution notices leave the build stage.
RUN windmill --version | grep -Fx "Windmill v1.910.0"
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/usr/local/cargo/git \
    --mount=type=cache,target=/src/backend/target \
    --mount=type=bind,source=scripts/windmill-notices.py,target=/tmp/notices.py \
    python3 /tmp/notices.py

FROM scratch AS distribution
COPY --from=build /usr/local/bin/windmill /usr/local/bin/windmill
COPY --from=build /src/LICENSE /src/LICENSE-AGPL /src/LICENSE-APACHE /src/backend/NOTICE /usr/share/doc/windmill/
COPY --from=build /notices/ /usr/share/doc/windmill/dependencies/
COPY WINDMILL-SOURCE.md /usr/share/doc/windmill/
LABEL org.opencontainers.image.source="https://github.com/Deploy-your-Startup/startup-factory-hub" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.description="Windmill v1.910.0 without enterprise. Source, license and build instructions: https://github.com/Deploy-your-Startup/startup-factory-hub/blob/main/WINDMILL-SOURCE.md"

FROM ${WINDMILL_DIST} AS payload
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash ca-certificates curl jq libssl3 libxmlsec1-openssl procps \
    && rm -rf /var/lib/apt/lists/*
COPY --from=payload / /
RUN windmill --version | grep -Fx "Windmill v1.910.0"
CMD ["windmill"]
