FROM docker:29.10.2-dind-rootless@sha256:e56c5ebc87cf108b571f65b11955793eeeda593c7ef40565e368a222c28f9ad9 AS engine_tools
FROM node:26.15.1-bookworm-slim AS node_tools
ARG CODEX_VERSION=0.167.0
ARG CLAUDE_CODE_VERSION=2.1.311
ARG PLAYWRIGHT_VERSION=1.66.0
RUN npm install --global @openai/codex@${CODEX_VERSION} @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} playwright-core@${PLAYWRIGHT_VERSION}
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv_tools
FROM windmill-base
COPY --from=engine_tools /usr/local/bin/docker /usr/local/libexec/docker-cli
COPY --from=engine_tools /usr/local/libexec/docker/cli-plugins/ /usr/local/libexec/docker/cli-plugins/
COPY --chmod=755 scripts/job-docker.py /usr/local/bin/docker
COPY --from=uv_tools /uv /usr/local/bin/uv
USER root
RUN apt-get update && apt-get install -y --no-install-recommends argon2 git curl ca-certificates build-essential python3 python3-venv \
    ripgrep procps postgresql libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2 \
    libpango-1.0-0 libcairo2 fonts-liberation fonts-noto-color-emoji chromium && rm -rf /var/lib/apt/lists/*
# Programs that read attachments. The guide for agents is in windmill_factory/attachments.py.
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-deu \
    ffmpeg file unzip p7zip-full libreoffice-calc-nogui libreoffice-writer-nogui libreoffice-impress-nogui \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node_tools /usr/local/bin/node /usr/local/bin/node
COPY --from=node_tools /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx && ln -sf /usr/local/lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex && ln -sf /usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe /usr/local/bin/claude && claude --version
ARG TARGETARCH
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN set -eu; arch="${TARGETARCH:-$(uname -m)}"; case "$arch" in arm64|aarch64) misearch=arm64;; amd64|x86_64) misearch=x64;; *) exit 1;; esac; \
    curl -fsSL "https://github.com/jdx/mise/releases/download/v2026.11.14/mise-v2026.11.14-linux-${misearch}.tar.gz" | tar -xz --strip-components=2 -C /usr/local/bin mise/bin/mise
# Native agent sessions run in their own container as this user. See scripts/agent_sessions.py.
RUN /usr/sbin/useradd --uid 1000 --create-home --shell /bin/bash agent && install -d -o agent -g agent /cache /workspace /session
WORKDIR /opt/factory
COPY requirements.txt ./
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv venv --python 3.12 /opt/factory/.venv && uv pip install --python /opt/factory/.venv/bin/python -r requirements.txt
COPY requirements-documents.txt ./
RUN uv venv --python 3.12 /opt/documents && uv pip install --python /opt/documents/bin/python -r requirements-documents.txt \
    && printf '#!/bin/sh\nexec /opt/documents/bin/python "$@"\n' > /usr/local/bin/document-python && chmod 755 /usr/local/bin/document-python
COPY --chmod=755 scripts/document-to-pdf.sh /usr/local/bin/document-to-pdf
COPY windmill_factory ./windmill_factory
COPY docs ./docs
COPY windmill ./windmill
COPY sprowi/experiment-metrics.mjs sprowi/measure-experiment.mjs ./sprowi/
COPY scripts/git-askpass.py scripts/install-windmill-native.py ./scripts/
ENV PATH=/opt/factory/.venv/bin:/usr/local/bin:/usr/bin:/bin
# /factory-data is persistent and executable. There is no noexec HOME tmpfs.
# Name the commit in Factory Engineer reports. Unknown when the build does not pass it.
ARG HUB_REVISION=""
ENV HUB_REVISION=$HUB_REVISION
ENV FACTORY_DATA=/factory-data HOME=/factory-data/worker-home
CMD ["windmill"]
