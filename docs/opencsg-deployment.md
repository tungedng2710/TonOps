# Deploy OpenCSG CSGHub on a second server

This runbook installs the TonOps build of CSGHub Community Edition v2.7.0 on a separate Linux server. The core hub includes Casdoor login, model, dataset, code, and prompt repositories, Git over HTTP and SSH, Git LFS, and bundled MinIO object storage. The patched image carries the avatar upload, portal permission and visibility, model Settings, repository-only Space creation, and catalog import fixes described in the [CSGHub component notes](../infra/csghub/README.md). The optional Docker services run the YOLO object detection and LaTeX OCR Spaces. General-purpose managed Spaces, model serving, fine-tuning, and evaluation require a separately configured Kubernetes Runner. [OpenCSG Docker deployment](https://opencsg.com/docs/en/csghub/101/install/docker/install)

The instructions assume a fresh instance with new accounts and volumes. A Git checkout contains the deployment code and demo source. Copying existing accounts, repository history, or objects requires a separate data migration. CSGHub uses its own Compose project and storage, independent of the TonOps ClearML, MLflow, Gitea, and RustFS projects.

## Clone and hand off to Codex

On the **target server**, use an account with access to the TonOps repository and the target Docker daemon. Open Codex from the checkout there or give it an authorized SSH session to that server.

```bash
git clone https://github.com/tungedng2710/TonOps.git
cd TonOps
git log -1 --oneline
```

For an existing clean checkout on the intended branch, use `git pull --ff-only` and record the resulting commit.

Copy this prompt into Codex and replace the bracketed values:

> Follow `docs/opencsg-deployment.md` in this checkout and deploy CSGHub on **[target SSH host or local hostname]**. Advertise **[client-reachable DNS name or IPv4 address]**. Enable **[core only / core and YOLO / core and both Spaces]**. For LaTeX OCR use **[CPU / NVIDIA GPU UUID]**. The intended access network is **[LAN/VPN or approved TLS ingress]**. If enabling Spaces, use namespace **[tungn197 or desired namespace]** and obtain the verified weights from **[approved source or staged directory]**. Execute the build, startup, and acceptance checks on the target. Keep credentials in private files or the browser's sign-in flow. Report the serving URLs, deployed commit and image ID, service health, and any checks that still need a browser session or missing input.

## 1. Preflight and network

Use Linux x86-64. Ubuntu 22.04 is the reference build environment. The Omnibus base uses glibc 2.35, so build the CGO binaries on Ubuntu 22.04 or an ABI-compatible build host. The image can be run on a newer x86-64 Docker host after building it on the compatible host and transferring it over a trusted channel with `docker image save` and `docker image load`. Allow at least 4 vCPUs and plan for 16 GiB RAM and 40 GiB free disk as a starting point for building locally. Add storage for repository and LFS growth. Docker caps the hub at 4 CPUs and 8 GiB. Each Space has a separate CPU and memory limit in [Compose](../compose.csghub.yaml).

Install Docker Engine with Compose v2.24.4 or newer, Git, Git LFS, Python 3, curl, Go 1.26 or newer, and a C/C++ toolchain with binutils. Use a Go release for Linux amd64. The build needs access to GitHub, Go module sources, and the OpenCSG image registry. Space builds also use Docker Hub and PyPI. [Install Docker on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Install Go](https://go.dev/doc/install)

```bash
hostname
uname -m
docker info --format '{{.Name}} {{.OSType}}/{{.Architecture}}'
docker compose version
git lfs version
python3 --version
go version
gcc --version
g++ --version
getconf GNU_LIBC_VERSION
df -h . /var/lib/docker
free -h
ss -ltn '( sport = :3000 or sport = :7872 or sport = :7874 or sport = :7875 )'
docker ps --filter label=com.docker.compose.project=mlops-csghub
docker volume ls --filter label=com.docker.compose.project=mlops-csghub
```

Inspect existing project state and port conflicts before starting. If the target already has CSGHub volumes, establish whether this is a fresh deployment or an update before reusing them. The default project, `mlops-csghub`, creates three persistent volumes on the target.

| Target TCP port | Purpose | Who needs access |
| --- | --- | --- |
| 3000 | Portal, public API, Git HTTP, and local Space routes | Browsers, API clients, and Git clients |
| 7872 | Casdoor login path | Browsers completing sign-in |
| 7874 | MinIO object transfers | Browsers and clients following upload and download URLs |
| 7875 | Git SSH | Clients using SSH remotes |

For the checked-in HTTP topology, restrict these ports to the trusted LAN or VPN. The published ports bind to all IPv4 interfaces by default. Apply restrictions at the network firewall or through Docker-aware host filtering. Docker port publishing can bypass UFW rules. For Internet access, configure TLS for the web, login, and object endpoints together, preserve upload sizes and signed object URLs through the proxy, and verify sign-in, avatar upload, and Git LFS through the public names before exposing the instance. The web URL override alone only changes the web origin. [Docker firewall behavior](https://docs.docker.com/engine/network/packet-filtering-firewalls/) · [OpenCSG configuration](https://opencsg.com/docs/en/csghub/101/install/docker/configuration)

## 2. Configure the target hostname

Create `.env.csghub` in the repo root. Replace both example hostnames with the same client-reachable hostname or IPv4 address. Use a bare hostname or IP in `CSGHUB_PUBLIC_HOST`. Keep this file for every subsequent Compose invocation. In a Bash session in the repo root:

```bash
umask 077
# Create once. On a rerun, inspect and retain the target's existing settings.
if [ ! -e .env.csghub ]; then
  cat > .env.csghub <<'ENV'
CSGHUB_PUBLIC_HOST=hub.example.internal
CSGHUB_EXTERNAL_URL=http://hub.example.internal:3000
ENV
fi
csghub_compose() {
  docker compose --env-file .env.csghub -f compose.csghub.yaml "$@"
}
csghub_compose config --quiet
```

Run `csghub_compose config --format json` and inspect the rendered `CSGHUB_OMNIBUS_CONFIG` and published ports locally. Confirm there are no references to the original server. Shell environment variables can override the env file, and the checked-in Compose includes fallback values from the original server. The rendered portal URL, MinIO URL, and both S3 endpoints must all use the target address. If host ports change, update the advertised endpoints and mappings together in a local override. Use the same file arguments for startup, status, stop, and redeploy.

## 3. Build the patched image

Build the full `local7` image even if only deploying the core. The checked-in Compose uses `pull_policy: never`. The builder fetches upstream commit `4354f80800b3e953a7f110572ebe94fd3daf8112`, runs focused Go tests, and builds `local2` and `local4` on top of the digest-pinned Omnibus image. The final layer adds the local Space backend and portal changes.

```bash
(
  set -euo pipefail
  repo_root="$(pwd)"
  python3 infra/csghub/build-avatar-fix.py
  build_dir="$repo_root/docker-data/csghub/local-space-build"
  upstream_dir="$repo_root/docker-data/csghub/avatar-build/source"
  patch="$repo_root/infra/csghub/local-space-runtime.patch"
  mkdir -p "$build_dir"
  if ! git -C "$upstream_dir" apply --reverse --check "$patch" 2>/dev/null; then
    git -C "$upstream_dir" apply --check "$patch"
    git -C "$upstream_dir" apply "$patch"
  fi
  (
    cd "$upstream_dir"
    CGO_ENABLED=1 GOMAXPROCS=4 go build -p 4 -tags ce \
      -o "$build_dir/csghub-server-local-space" ./cmd/csghub-server
  )
  cp infra/csghub/configure-local-space.py "$build_dir/"
  docker build -t mlops-csghub:v2.7.0-ce-local7 \
    -f infra/csghub/Dockerfile.local-space "$build_dir"
  docker image inspect mlops-csghub:v2.7.0-ce-local7 \
    --format '{{.Id}} {{.Os}}/{{.Architecture}}'
)
```

If the build tries to pull `mlops-csghub:v2.7.0-ce-local2` or `local4` from a registry, check `docker context show` and `docker buildx ls`. Use the builder backed by the local Docker daemon where the intermediate images were built. For a `GLIBC_*` startup error, rebuild both patched binaries on the compatible build host. Run the commands from a fresh checkout or move the ignored upstream build directory aside if the pinned source or patch state cannot be reconciled.

## 4. Start and verify the core

```bash
csghub_compose up -d --wait --wait-timeout 900 csghub
csghub_compose ps csghub
csghub_compose exec -T csghub csghub-ctl status
csghub_compose exec -T csghub curl -fsS http://127.0.0.1:8080/healthz
```

The first bootstrap can take several minutes. For failures, inspect `csghub_compose logs --tail=150 csghub` and the individual service statuses. The initial administrator is `root`. The operator should retrieve and rotate the generated password through a private session. This command displays the credential on its terminal, so run it outside Codex transcripts and shared logs.

```bash
csghub_compose exec -T csghub cat /etc/csghub/init_root_password
```

Keep bulk catalog import disabled. When Temporal is ready, check the schedule and pause it if present and unpaused. A missing schedule is acceptable if the services are healthy, `server.multi_sync.enabled` is false, and no bulk workflow is running. A Temporal connection error needs investigation.

```bash
csghub_compose exec -T csghub temporal schedule describe \
  --schedule-id sync-as-client-schedule
# Run when the schedule exists and is unpaused.
csghub_compose exec -T csghub temporal schedule toggle \
  --schedule-id sync-as-client-schedule --pause \
  --reason "Keep bulk catalog import disabled"
csghub_compose exec -T csghub temporal workflow list \
  --query "WorkflowType = 'SyncAsClientWorkflow' AND ExecutionStatus = 'Running'" \
  -o json
```

Expect an empty running-workflow list. Pausing prevents future scheduled runs. If a run is active on this target, inspect its ID and state before taking action. Explicit per-repository mirroring remains available.

From a client on the intended access network, open the advertised portal URL and complete sign-in. Create a disposable private repository, push and clone it with Git, and round-trip a small LFS object to exercise the client-facing storage URL. If Git SSH is in scope, add a test public key and use the SSH clone URL advertised by CSGHub. Check profile avatar save and reload, model Settings as the repository owner, and `/admin_panel/sync` as an administrator. Verify that an ordinary account lacks admin access.

## 5. Add the optional local Spaces

### Stage and verify the model files

Obtain weights through an authorized transfer from the original deployment checkout, or clone the source repositories through an authenticated Git endpoint and run `git lfs pull`. The YOLO weights come from `spaces/tungn197/yolo-object-detection`. The OCR weights and license come from `models/tungn197/latex-ocr-onnx`. Stage them at the paths below. These files are ignored by Git. The six sample images and annotations are already checked in under [the OCR Space's static directory](../infra/csghub/latex-space/static/).

Use the checksums below for an exact copy of the reference runtime weights. For YOLO only, verify the first entry. A failed checksum can indicate that Git LFS left a pointer file or that the source model version changed.

```bash
sha256sum -c <<'SUMS'
17c61d1385a761004d3138722c9da16b1442ab7ed7d9ececa82267be85664016  infra/csghub/yolo-space/yolo12n.onnx
4d85c7bf8ab5740f5fb031474997bc61ed3dbd143593a599d118a22cc9a2d57b  infra/csghub/latex-space/weights/config.yaml
bd695497bf1b22279b7626f5916c79226e1e244c84355f8da7edfd2d921d0072  infra/csghub/latex-space/weights/decoder.onnx
01bf5dc25539ca0cd5b1bd29296ea495977a6ba5f629dc4178277809d26e5e7d  infra/csghub/latex-space/weights/encoder.onnx
e0b075c39700f64d50400f39c8fc186bbb3b5d84d31864008313f376603aca9d  infra/csghub/latex-space/weights/image_resizer.onnx
1dc27b18d6a518d0d5ff3f4bb7bd98521fe80ad39e5b2a246d4109f1bb9d5019  infra/csghub/latex-space/weights/tokenizer.json
SUMS
```

### Start the selected runtimes

YOLO uses CPU. CUDA OCR requires a compatible NVIDIA driver and NVIDIA Container Toolkit configured for Docker. Run `nvidia-smi -L`, select the target GPU by UUID, and add `CSGHUB_LATEX_GPU_DEVICE=GPU-...` to `.env.csghub`. Verify Docker GPU access before startup. The OCR app fails at startup if any ONNX graph fails to use the CUDA provider. [NVIDIA Container Toolkit installation](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)

```bash
# YOLO only
csghub_compose up -d --build --wait --wait-timeout 300 yolo-space

# Both Spaces, with NVIDIA CUDA for OCR
csghub_compose up -d --build --wait --wait-timeout 300 yolo-space latex-space
```

For CPU OCR, create the ignored file `.env.csghub.cpu.yaml` with this Compose override:

```yaml
services:
  latex-space:
    image: mlops-csghub-latex-space:cpu
    build:
      args:
        ONNXRUNTIME_PACKAGE: "onnxruntime==1.26.0"
    deploy: !reset null
    environment:
      LATEX_OCR_DEVICE: cpu
```

Add the override to the Bash function used for all further Compose operations:

```bash
csghub_compose() {
  docker compose --env-file .env.csghub -f compose.csghub.yaml \
    -f .env.csghub.cpu.yaml "$@"
}
csghub_compose config --quiet
csghub_compose up -d --build --wait --wait-timeout 300 yolo-space latex-space
```

### Create and bind the Space repositories

On the new hub, create or select the `tungn197` user or organization namespace. From an authenticated session create private Docker SDK Spaces named `yolo-object-detection` and `latex-ocr` for the runtimes selected above. When there is no Runner, leave compute unset. Use the Git URL displayed on each Space's Files tab and push the corresponding app source from [YOLO](../infra/csghub/yolo-space/) or [LaTeX OCR](../infra/csghub/latex-space/) into the root of its default branch, including its Dockerfile. If publishing the weights to the Space Files tab, track ONNX files with Git LFS. Use separate clones for the Space pushes. [OpenCSG Space repository creation](https://opencsg.com/docs/en/csghub/101/function/space/create_space_repo)

For a different namespace, change both path mappings in [configure-local-space.py](../infra/csghub/configure-local-space.py) and the matching `CSGHUB_SPACE_ACCESS_URL` values in [compose.csghub.yaml](../compose.csghub.yaml) before building. Update the Space README links when publishing the demo repositories. Rebuild the final image and recreate `csghub` if the runtime mapping changes.

In this TonOps patch, the App tab resolves a configured Docker runtime when the Space record's cluster ID is `local-docker`. After the Dockerfile push, run the following binding for each selected Space. This is a targeted database update for the pinned version. The guard requires an existing private Docker Space with an app file and an empty or already-local cluster ID.

```bash
bind_csghub_space() {
  csghub_compose exec -T csghub csghub-ctl psql -X -U postgres \
    -d csghub_server -v ON_ERROR_STOP=1 -v space_path="$1" <<'SQL'
UPDATE spaces AS s
SET cluster_id = 'local-docker'
FROM repositories AS r
WHERE s.repository_id = r.id
  AND r.path = :'space_path'
  AND r.private IS TRUE
  AND s.sdk = 'docker'
  AND s.has_app_file IS TRUE
  AND coalesce(s.cluster_id, '') IN ('', 'local-docker')
RETURNING r.path, s.cluster_id;
SQL
}
bind_csghub_space tungn197/yolo-object-detection
# For the OCR runtime, also run:
bind_csghub_space tungn197/latex-ocr
```

Expect one returned row and `UPDATE 1` for each selected Space. For `UPDATE 0`, confirm the namespace, visibility, Docker SDK, app file on the default branch, and current cluster assignment before retrying. Compose manages these services. Use Compose to restart their runtimes.

Open each Space's **App** tab while signed in. Check inference with the built-in bus or formula sample, and compare OCR health with the selected CPU or CUDA mode. In a signed-out browser and as a user without repository access, verify the private app path under `/local-spaces/<namespace>/<space>/` refuses access. A 502 points to the internal runtime or its health. A 403 for the intended user points to repository permissions or an incorrect access URL. Space services have no published host ports.

For parity with the OCR Space's linked repository pages, create `<namespace>/latex-ocr-onnx` as a model repository and push the model assets using Git LFS. Create `<namespace>/latex-ocr-samples` as a dataset and push the checked-in sample images and annotations with their relative paths intact. Grant the intended users access to the linked repositories.

## 6. Record and maintain the deployment

Record the target hostname, Git SHA, image IDs, Compose project, enabled Spaces, and validation results. Include portal, login, storage, and SSH endpoints, plus any checks that could not be completed. Keep .env settings, keys, logs, and backups with the deployment's private operational records.

The default named volumes are `mlops-csghub_csghub-etc` for configuration and keys, `mlops-csghub_csghub-data` for databases, Git and object storage, and `mlops-csghub_csghub-logs` for service logs. For an update, preserve the existing image and local configuration and take a consistent backup of all three volumes with the stack stopped or via a coordinated storage snapshot. Restore the matching volume set if reverting across a database migration. Moving an existing instance also requires a plan for the original hostname, redirects, and stored object URLs.

```bash
# Stop the project while retaining containers and volumes.
csghub_compose stop
# Resume the containers previously created by this project.
csghub_compose start
```

For a redeploy, use the recorded env file and override files, rebuild the selected images, and run `up -d --wait` with the same explicit service list. Preserve the volumes by avoiding `down -v`. Repeat the client-facing sign-in, LFS, and Space checks after changes.
