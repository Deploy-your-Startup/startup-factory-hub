# Factory is a static surface with a transparent proxy to Windmill.
FROM node:26.15.0-bookworm-slim
WORKDIR /opt/factory
COPY static ./static
COPY windmill/actions.json ./windmill/actions.json
COPY scripts/channel-api.mjs ./scripts/channel-api.mjs
COPY scripts/uploads.mjs ./scripts/uploads.mjs
COPY scripts/serve-ui.mjs ./scripts/serve-ui.mjs
ENV HOST=0.0.0.0 PORT=8787 WM_BASE_URL=http://windmill:8000 WM_WORKSPACE=factory
USER node
CMD ["node", "scripts/serve-ui.mjs"]
