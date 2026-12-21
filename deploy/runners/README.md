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
