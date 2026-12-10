# Factory is a static surface with a transparent proxy to Windmill.
FROM node:22.22.1-bookworm-slim
WORKDIR /opt/factory
COPY static ./static
COPY windmill/actions.json ./windmill/actions.json
COPY scripts/serve-ui.mjs ./scripts/serve-ui.mjs
ENV HOST=0.0.0.0 PORT=8787 WM_BASE_URL=http://windmill:8000 WM_WORKSPACE=factory
USER node
CMD ["node", "scripts/serve-ui.mjs"]
