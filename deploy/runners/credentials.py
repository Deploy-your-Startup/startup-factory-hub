"""Print a strategic merge patch for one trusted Hub Deployment. Contains no secret values."""

import argparse
import json


def sidecar(image, name, script, volume, mount, env):
    port = 9460 if name == "credentials" else 9461
    probe = f"import socket; socket.create_connection(('127.0.0.1', {port}), 1).close()"
    return dict(
        name=name,
        readinessProbe={"exec": {"command": ["python", "-B", "-c", probe]}, "periodSeconds": 5},
        image=image,
        imagePullPolicy="Never",
        workingDir="/opt/factory",
        command=["python", "-B", script],
        env=[dict(name=k, value=v) for k, v in env.items()],
        volumeMounts=[dict(name=volume, mountPath=mount, readOnly=True)],
        resources=dict(requests=dict(cpu="25m", memory="64Mi"), limits=dict(cpu="1200m", memory="450Mi")),
        securityContext=dict(
            allowPrivilegeEscalation=False,
            readOnlyRootFilesystem=True,
            runAsNonRoot=True,
            runAsUser=65532,
            capabilities=dict(drop=["ALL"]),
            seccompProfile=dict(type="RuntimeDefault"),
        ),
    )


def patch(name, image, synthetic):
    primary = dict(name=name, image=image)
    spec = dict(automountServiceAccountToken=False, containers=[primary])
    if name == "ui":
        primary["env"] = [dict(name="FACTORY_PRIVATE_CREDENTIALS", value="1")]
    elif name in ("control", "worker"):
        env = {"SYNTHETIC_UPSTREAM": "http://127.0.0.1:9461"} if synthetic else {}
        broker = sidecar(image, "credentials", "scripts/credential-broker.py", "keys", "/run/credentials", env)
        spec["containers"].append(broker)
        spec["volumes"] = [dict(name="keys", secret=dict(secretName="factory-credentials"))]
        if synthetic:
            fixture = sidecar(
                image, "fixture", "tests/native/credential_fixture.py", "fixture-auth", "/fixture",
                dict(HOME="/tmp", GIT_CONFIG_NOSYSTEM="1", PYTHONPATH="/opt/factory"),
            )
            fixture["volumeMounts"].append(dict(name="fixture-temp", mountPath="/tmp"))
            spec["containers"].append(fixture)
            spec["volumes"].extend([
                dict(name="fixture-auth", configMap=dict(name="factory-fixture")),
                dict(name="fixture-temp", emptyDir=dict(medium="Memory", sizeLimit="32Mi")),
            ])
    return dict(spec=dict(template=dict(spec=spec)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deployment", choices=["control", "worker", "windmill", "ui"])
    parser.add_argument("image")
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    print(json.dumps(patch(args.deployment, args.image, args.synthetic)))
