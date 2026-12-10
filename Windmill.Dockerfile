# syntax=docker/dockerfile:1
FROM rust:1.90-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
    clang cmake libclang-dev libssl-dev libxmlsec1-dev protobuf-compiler \
    && rm -rf /var/lib/apt/lists/*
# v1.600.0. Use the public source and its Cargo.lock for both server and workers.
ADD --keep-git-dir=true --checksum=ce45cf442a19dec4fb6b877b7ae760ca8288fdd7 https://github.com/windmill-labs/windmill.git#v1.600.0 /src
WORKDIR /src/backend
ENV SQLX_OFFLINE=true
# The Factory runs bash scripts and evaluates JavaScript expressions inside flows.
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/usr/local/cargo/git \
    --mount=type=cache,target=/src/backend/target \
    cargo build --locked --release --jobs 2 --package windmill --bin windmill \
      --no-default-features --features deno_core \
    && install -m 755 target/release/windmill /usr/local/bin/windmill

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash ca-certificates curl jq libssl3 libxmlsec1-openssl procps \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/bin/windmill /usr/local/bin/windmill
COPY --from=build /src/LICENSE /src/LICENSE-AGPL /src/LICENSE-APACHE /src/backend/NOTICE /usr/share/doc/windmill/
RUN windmill --version | grep -Fx "Windmill v1.600.0"
CMD ["windmill"]
