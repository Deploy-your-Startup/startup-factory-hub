# Offline Kubernetes command runners (synthetic pilot)

Keep Compose on its default installer. Only on the dedicated single-node pilot,
pass `--kubernetes-runners` to `scripts/install-windmill-native.py` when installing
the native scripts. This binds the opt-in to their version. Existing pinned
flows keep their original execution path. Drain the pilot first. Reinstall
without the flag to restore the previous routing for new flows.

Windmill OSS 1.910.0 schedules the installed Bash execute_stage scripts on
factory-work. Keep the Git checkouts, model requests and verification evidence
on trusted Windmill workers. Windmill workers need database access. A separate
controller leases one Kubernetes Job per active order for project shell tools,
hooks and checks. No Kubernetes token goes to Windmill or to project jobs.
Up to two concurrent leases are supported. The first command opens the lease.
Human pauses, cancellation and completion release it. It expires after 90
idle seconds. A hard deadline and TTL bound orphan lifetimes on a live cluster.
After a controller restart, interrupted commands fail instead of replaying.

## Deployment prerequisites

* Use the private pilot layout (factory-hub, factory PVC, single amd64 node).
  Prepare a root-owned order-queue directory on that volume, accessible only
  to trusted services. The controller mounts only that subdirectory. Do not
  mount this volume in project jobs. Use two trusted consumers for parallel work.
* Build Controller.Dockerfile with the pilot HUB_IMAGE and a verified Linux
  kubectl binary matching the cluster in the build context. Preload that image
  and a trusted minimal project image containing sleep, Python 3 and the tools
  for the selected checks. The project never chooses an image or a mount.
* Install a node-local seccomp allowlist named factory-offline.json under the
  kubelet seccomp directory. Start with the node runtime's default restrictions
  and disallow internet sockets from process startup, including socket,
  socketcall and io_uring_setup. Verify enforcement on the actual node.
* Render controller.yaml in the private deployment. Supply CONTROLLER_IMAGE,
  PROJECT_IMAGE and the exact API service and endpoint host CIDRs. Use a fresh
  dedicated factory-runners namespace. Keep other workloads, volumes, secrets
  and privileged service accounts out of it. The controller's Role can create
  Jobs and execute commands only there. Limits mirror the pilot's existing
  control and work containers. Check node headroom before enabling concurrency.
* Install the native Hub release with the flag only after the controller writes
  its heartbeat. Check the installed script and test a new order. Missing
  controllers fail closed. No Docker socket, shell fallback or network mode
  override is available in this profile.

## Verification and limits

In an isolated synthetic workspace run tests/native/kubernetes_orders.py model
on loopback in each work pod and configure the fixture provider shown in that
test. Run its orders command in the trusted test harness with SYNTHETIC_ORDERS=1,
the test workspace and the persistent test data directory. Observe both distinct
pods while both marker files exist in their respective scratch volumes, verify
that each peer marker is absent, then verify both Jobs disappear. Each order
uses real Git, a generated native flow, a simulated approval and an offline
model. One exercises rework. Never print the fixture contents.

The file exchange supports regular files (8 MiB total, 4096 files), executable
bits and a fresh checkout per command. Links and nested Git metadata are
rejected. Only the project's scratch volume persists within a lease. Commands
must work offline without .git. This pilot does not cover browser previews,
interactive model clients, container builds or publishing. The trusted services
still share data and database access. Job arguments can retain credentials.
Use test data and fake credentials only.

## Private credential pilot

Use an isolated, synthetic workspace. Windmill OSS 1.910.0 still schedules the
native scripts. A Windmill variable resolved by a script would put plaintext
in that worker. Instead, only a separate process in each trusted worker pod
mounts the keys. All scripts sharing that pod can exercise the broker's
allowlist. This is one trust domain, unsuitable for mutually untrusted tenants.

1. Generate a test RSA key and random model key locally. Store the PEM, key
   and policy as one JSON object in an operator Ansible Vault using
   `startup secrets update --field-stdin`. Render only those three files
   into the `factory-credentials` Secret via a no-log deployment task using
   stdin and server-side apply. Require encrypted cluster storage and restrict
   Secret, exec and pod creation permissions. Keep the Vault password local.
   File names are `app.pem`, `model-key` and `policy.json`. The test policy is
   `{"client_id":"fixture-app","model":"fixture","repositories":{"example/search":42}}`.
2. Build the pilot image including scripts/credential-broker.py, the native
   tests and engine-check fixture. Create ConfigMap factory-fixture with app.pub
   and digest (hex SHA-256 of the full model Bearer header value). Import images
   on the node. With the queue idle, render
   `python deploy/runners/credentials.py DEPLOYMENT IMAGE --synthetic` for ui
   (UI image), windmill, control and worker. Apply each strategic patch to its
   corresponding Deployment and wait for rollouts. No Service exposes a broker.
   Install native scripts with both `--kubernetes-runners --private-credentials`.
3. Run tests/native/managed_order.py from the trusted Windmill test driver with
   SYNTHETIC_ORDERS=1 and the existing synthetic fixture provider. This replaces
   the pilot default with a keyless loopback provider. Check runner cleanup and
   inspect new records for test markers without printing values.

The UI proxy refuses personal credential operations and known secret fields before
enqueue. Keep Windmill itself private. Free text and historical job data are
not scrubbed. Never paste secrets. Direct operator access remains privileged.
The broker permits Git upload-pack reads and a fixed chat model only. Keep
outbound traffic closed for this test. Live GitHub App access, HTTPS model_url,
egress controls, revocation and write access need separate validation.
Use fresh deployments for any future change of trust domain. Strategic merge
preserves omitted fields, including fixture containers and environment entries.
Local Compose does not enable these options.

## Restrict the dedicated pilot

Use only with the synthetic credential profile, one trusted operator, encrypted
k3s secrets, a working policy engine and the existing controller-api rule.
Never apply the namespace-wide policy to a shared namespace. Keep the queue
idle during rollout. Record the previous manifests securely for rollback.

1. Provision distinct LOGIN roles pilot_control and pilot_worker in the test
   database. Require NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION
   NOBYPASSRLS. Grant each the existing windmill_admin and windmill_user roles
   as described in the [Windmill setup](https://www.windmill.dev/docs/advanced/self_host).
   These memberships still allow extensive database access including SET ROLE
   windmill_admin. The server retains its migration account. Never grant either
   worker login to project commands.
2. Generate independent random test passwords locally or inside the trusted
   provisioning process. Use psql's password prompt and no-log tasks. Provision
   factory-db-control and factory-db-worker Secrets with key url via stdin.
   Use the short Service name db, port 5432 and database windmill. Do not copy
   server credentials or place passwords in arguments, manifests in Git or logs.
3. In the private Ansible deployment pass the JSON Service list from factory-hub
   to deploy/runners/access.py on stdin using Python. Validate the returned
   patches with server dry-run and apply as strategic Deployment patches.
   Wait for each rollout and verify live login names before proceeding. Re-render
   when a Service is recreated. The static aliases replace cluster DNS.
4. Apply the returned policies in order. The last replaces the old internal
   policy with default deny. Check for additional policies, since allow rules
   are additive. Keep controller-api for the dedicated controller only.
   The UI calls Windmill on TCP 8000, the server calls UI on 8787 for the
   authenticated CLI check, and the server connects to PostgreSQL on 5432.
   Both workers reach only Windmill and PostgreSQL through these rules.
   The fixture and broker share pod loopback. No external provider is enabled.
5. Exercise the managed order and remote status browser check. Verify worker
   TCP access to UI, cluster DNS and the Kubernetes API Service is denied.
   Inspect both actual worker processes for zero effective capabilities,
   NoNewPrivs and absent service account tokens. The image and release mount
   are read-only. The pilot retains UID 0 for existing owner-only files in the
   shared data volume. This is not tenant isolation. Mounts and temporary
   storage still allow writes. NetworkPolicy does not fully isolate the local
   node or distinguish containers in one pod. See the [Kubernetes limits](https://kubernetes.io/docs/concepts/services-networking/network-policies/).

## Optional public input for the restricted pilot

The worker and credential sidecar share a network namespace. A Kubernetes
egress rule on that pod would grant both containers the same Internet access.
Use the separate broker reader in `egress.py` instead. Keep Windmill scheduling
and the existing offline project Jobs. No Compose settings change.

The reader loads the pinned [Python ignore file](https://github.com/github/gitignore/blob/2dd7806f98e9d52e8568c52afe126c0721f38dcf/Python.gitignore)
from the GitHub API once on startup and checks its SHA-256. It also checks
the TLS certificate of api.openai.com without making an HTTP request. Only
after both checks succeed does it accept requests for the cached public bytes.
The caller cannot choose an upstream URL, headers or body. No model traffic,
tokens, prompts or project files are sent to either provider.

For an existing restricted test installation with the synthetic provider:

1. Build the pilot image including scripts/broker_reader.py alongside the broker
   and both native fixture modules. Import the immutable image on the node.
   Verify the default-deny policies in both namespaces and check for additional
   grants. Keep the queue idle during changes.
2. In the private Ansible deployment generate an independent 32-byte random
   token encoded as lowercase hex. Create Secret broker-reader-auth with key
   token via stdin under no-log. Only the local credential sidecars mount it.
   The reader receives only the hex SHA-256 of the full Bearer header value.
3. On the trusted node resolve each name in egress.HOSTS to one public IPv4
   address. Apply egress.objects(image, addresses, digest) in order, then wait
   for the reader. Pinning the same addresses in hostAliases and NetworkPolicy
   avoids granting DNS to the pod. Re-render on address changes. Never widen
   to a CIDR range to work around an outage. IP rules alone do not authenticate
   hosts on shared infrastructure. The application also fixes hostnames, paths
   and certificate checks. Keep the reader image trusted.
4. Apply egress.client_patch(image, service_ip) as a strategic patch to control
   and worker, using the ClusterIP of broker-reader. Both fixtures fetch the
   same input through the local broker and embed the rules as data in the test
   repository. The scoped internal token protects cached public data only.
   In-cluster traffic uses HTTP. The reader has no key mounts or service token.
5. Run the managed order. Verify the rule searches, denial of IPv4/IPv6 TCP
   and UDP socket creation in the project process, cleanup, negative probes
   from the workers and the authenticated browser. A general Internet proxy,
   live model calls and private repository access are outside this profile.
