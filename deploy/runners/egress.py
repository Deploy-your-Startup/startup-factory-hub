"""Opt-in public input for the existing restricted synthetic pilot."""

import ipaddress
import re

HOSTS = ("api.github.com", "api.openai.com")
NAME = "broker-reader"
NS = "factory-hub"
PORT = 9462


def resource(kind, name, spec):
    return dict(apiVersion={"Deployment": "apps/v1", "NetworkPolicy": "networking.k8s.io/v1",
                            "Service": "v1"}[kind], kind=kind, metadata=dict(name=name, namespace=NS), spec=spec)


def objects(image, addresses, digest):
    if set(addresses) != set(HOSTS) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Unexpected reader configuration")
    aliases, peers = [], []
    for host in HOSTS:
        ip = ipaddress.IPv4Address(addresses[host])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("Only public unicast endpoints are supported")
        peers.append({"ipBlock": {"cidr": f"{ip}/32"}})
        aliases.append(dict(ip=str(ip), hostnames=[host]))
    labels = {"app": NAME}
    reader = {"matchLabels": labels}
    clients = {"matchExpressions": [{"key": "app", "operator": "In", "values": ["worker", "control"]}]}
    ports = [dict(protocol="TCP", port=PORT)]
    yield resource("NetworkPolicy", NAME, dict(
        podSelector=reader, policyTypes=["Ingress", "Egress"],
        ingress=[{"from": [{"podSelector": clients}], "ports": ports}],
        egress=[dict(to=peers, ports=[dict(protocol="TCP", port=443)])],
    ))
    yield resource("NetworkPolicy", "to-" + NAME, dict(
        podSelector=clients, policyTypes=["Egress"],
        egress=[dict(to=[{"podSelector": reader}], ports=ports)],
    ))
    yield resource("Service", NAME, dict(type="ClusterIP", selector=labels, ports=ports))
    container = dict(
        name=NAME, image=image, imagePullPolicy="Never",
        command=["python", "-B", "/opt/factory/scripts/broker_reader.py"],
        env=[dict(name="READER_AUTH_SHA256", value=digest)],
        resources=dict(requests=dict(cpu="25m", memory="64Mi"), limits=dict(cpu="1200m", memory="450Mi")),
        securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True,
                             capabilities={"drop": ["ALL"]}, runAsNonRoot=True, runAsUser=65532,
                             seccompProfile=dict(type="RuntimeDefault")),
        readinessProbe=dict(tcpSocket=dict(port=PORT), periodSeconds=5),
    )
    pod = dict(containers=[container], enableServiceLinks=False, automountServiceAccountToken=False,
               dnsPolicy="None", dnsConfig={"nameservers": ["127.0.0.1"]}, hostAliases=aliases)
    yield resource("Deployment", NAME, dict(
        replicas=1, strategy={"type": "Recreate"}, selector=reader,
        template=dict(metadata=dict(labels=labels), spec=pod),
    ))


def client_patch(image, service_ip):
    flag = [dict(name="PUBLIC_INPUT", value="1")]
    return {"spec": {"template": {"spec": dict(
        hostAliases=[dict(ip=str(ipaddress.IPv4Address(service_ip)), hostnames=[NAME])],
        volumes=[dict(name="reader-auth", secret=dict(secretName="broker-reader-auth"))],
        containers=[
            dict(name="credentials", image=image, env=flag,
                 volumeMounts=[dict(name="reader-auth", mountPath="/run/reader", readOnly=True)]),
            dict(name="fixture", image=image, env=flag),
        ],
    )}}}

