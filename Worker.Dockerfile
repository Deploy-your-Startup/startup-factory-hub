FROM node:22.22.1-bookworm-slim AS node_tools
ARG CODEX_VERSION=0.167.0
RUN npm install --global @openai/codex@${CODEX_VERSION}
FROM ghcr.io/windmill-labs/windmill:1.600.0
USER root
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates build-essential python3 python3-venv && rm -rf /var/lib/apt/lists/*
COPY --from=node_tools /usr/local/bin/node /usr/local/bin/node
COPY --from=node_tools /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx && ln -sf /usr/local/lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex
ARG TARGETARCH
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN set -eu; arch="${TARGETARCH:-$(uname -m)}"; case "$arch" in arm64|aarch64) uvarch=aarch64; misearch=arm64;; amd64|x86_64) uvarch=x86_64; misearch=x64;; *) exit 1;; esac; \
    curl -fsSL "https://github.com/astral-sh/uv/releases/download/0.9.26/uv-${uvarch}-unknown-linux-gnu.tar.gz" | tar -xz --strip-components=1 -C /usr/local/bin "uv-${uvarch}-unknown-linux-gnu/uv"; \
    curl -fsSL "https://github.com/jdx/mise/releases/download/v2026.11.14/mise-v2026.11.14-linux-${misearch}.tar.gz" | tar -xz --strip-components=2 -C /usr/local/bin mise/bin/mise
WORKDIR /opt/factory
COPY requirements.txt ./
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv venv --python 3.12 /opt/factory/.venv && uv pip install --python /opt/factory/.venv/bin/python -r requirements.txt
COPY windmill_factory ./windmill_factory
COPY windmill ./windmill
COPY factory.yaml ./
COPY scripts/git-askpass.py scripts/install-windmill-native.py ./scripts/
ENV PATH=/opt/factory/.venv/bin:/usr/local/bin:/usr/bin:/bin
# /factory-data is persistent and executable. There is no noexec HOME tmpfs.
ENV FACTORY_DATA=/factory-data HOME=/factory-data/worker-home
CMD ["windmill"]
