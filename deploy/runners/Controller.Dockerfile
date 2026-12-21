ARG HUB_IMAGE
FROM ${HUB_IMAGE}
COPY --chmod=755 kubectl /usr/local/bin/kubectl
COPY scripts/kubernetes-runner.py /opt/factory/scripts/
COPY windmill_factory/order_workspace.py /opt/factory/windmill_factory/
