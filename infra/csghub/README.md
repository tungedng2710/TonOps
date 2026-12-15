# CSGHub

Community Edition v2.7.0, deployed in its own Docker Compose project
(`mlops-csghub`). The local image extends the pinned official Omnibus image with
avatar validation and portal role compatibility fixes in the user service,
plus a model permission response compatibility fix and a catalog importer guard.

From the repository root:

```bash
python3 infra/csghub/build-avatar-fix.py
docker compose -f compose.csghub.yaml up -d
docker compose -f compose.csghub.yaml ps
docker compose -f compose.csghub.yaml exec csghub csghub-ctl status
```

Open <http://27.66.108.30:3000>. The web app binds to `0.0.0.0:3000`.
The supported authentication flow also uses port 7872; object transfers use
port 7874, and Git SSH uses port 7875. These ports bind to all IPv4 interfaces.
Ports 7871 and 7873 were freed by stopping their previous services. PostgreSQL,
Redis, and other internal services have no published host ports.

The initial administrator is `root`. Retrieve the generated credentials locally
(the output is `root:<password>`):

```bash
docker compose -f compose.csghub.yaml exec csghub cat /etc/csghub/init_root_password
```

Configuration, service logs, databases, and repositories persist in the named
volumes `mlops-csghub_csghub-etc`, `mlops-csghub_csghub-logs`, and
`mlops-csghub_csghub-data`. The container restarts automatically unless stopped.
It has an 8 GiB memory limit and a four CPU quota, and requests no GPU devices.
Automatic catalog synchronization is disabled to keep the installation empty
until models or datasets are deliberately imported.

## Automatic catalog importer

Upstream has two bulk catalog import paths: the standalone sync command and a
Temporal `SyncAsClientWorkflow` schedule. Disabling `server.multi_sync.enabled`
alone did not stop the workflow activity. `catalog-import-guard.patch` makes the
activity honor that flag. Both the API and Temporal worker use the patched
backend executable. Explicit per-repository mirror workers remain available.

The existing `sync-as-client-schedule` was also paused, and its active bulk
workflow terminated. The paused schedule persists in the Temporal database.
Check it with:

```bash
docker compose -f compose.csghub.yaml exec csghub temporal schedule describe --schedule-id sync-as-client-schedule
```

For a deliberately requested future bulk import, enable the configuration flag
and explicitly unpause the schedule. A configured token and concurrency value
do not restrict bulk catalog import to selected repositories.

Guard verification:

```bash
CGO_ENABLED=1 go test -tags ce ./api/workflow/activity -run '^TestSyncAsClient'
```

Tests passed. After recreating the container, the schedule remained paused,
there were zero running bulk catalog workflows, and catalog counts stayed stable.

## Avatar uploads

The upstream user service rejects image URLs on ports other than 80/443 and
rejects the portal's uploaded files because S3 labels them as
`application/octet-stream`. The local image accepts the exact configured public
S3 origin and verifies PNG/JPEG content from a bounded byte read. Private IP and
redirect protections remain enabled; other origins retain the original rules.

The builder uses upstream server revision
`4354f80800b3e953a7f110572ebe94fd3daf8112` (the version embedded in the official
image), applies `avatar-storage.patch`, runs the image validation tests, and
compiles a user-service entry point. Go 1.26+ and a C/C++ toolchain are required.
Build output is under the ignored `docker-data/csghub/avatar-build` directory.
`Dockerfile.avatar` changes the user service's executable. `Dockerfile.api-compat`
adds the executable used by the API and Temporal worker services. Other bundled
services continue to use the upstream binary.

Validation of the local fix:

```bash
go test common/utils/common/url.go common/utils/common/url_test.go common/utils/common/avatar_storage_test.go
CGO_ENABLED=1 go test -tags ce ./common/utils/common
CGO_ENABLED=1 go test -tags ce ./user/component -run TestUserComponent_UpdateByUUID
```

All passed against the pinned source. Browser verification confirmed upload,
profile Save (HTTP 200), and avatar rendering after reload with the affected
account; its original avatar was restored afterward. The full upstream suite
was not run. `make lint GO_TAGS=ce` could not run because `golangci-lint` is not
installed on this host.

## Multi-Sync administration

Multi-Sync settings are at `/admin_panel/sync`. The bundled portal expects
legacy `admin` or `super_user` role names, while the backend returns
`super_admin`. The local user-service patch supplies the legacy `admin` alias
only in internal full-profile responses for users with a verified global `*`
administrator grant. Database role assignments and backend permission checks
remain authoritative; ordinary users receive no administrator alias.

Community Edition supports global administrators for this page. Granting access
to an ordinary account requires a separate administrator role assignment.
Opening the page does not enable the disabled automatic catalog importer.

The role compatibility fix was validated with:

```bash
CGO_ENABLED=1 go test -tags ce ./user/component -run 'TestUserComponent_(Get_|CanAdmin|UpdateByUUID)'
CGO_ENABLED=1 go test -tags ce ./user/component
```

Both passed. Browser checks confirmed `root` can open the settings page and
read its API, while an ordinary account still receives Unauthorized.

## Model Settings tab

The legacy portal reads `can_manage` to show repository Settings, while the
backend emits `can_admin`. `model-settings-compat.patch` includes both fields in
model detail responses, derived from the same authoritative administrator
permission. The API service uses a patched binary from the same pinned revision.
Backend authorization and the confirmation required for deletion are unchanged.
The frontend also hides Settings while an entry is `pending`, preventing catalog
cleanup before downloading it. `patch-model-tabs.py` verifies and extracts the
pinned component asset from the portal binary, retains the permission check,
and removes that extra status check. Nginx serves this asset override with
`Cache-Control: no-cache`. Existing browsers may need one hard refresh.

Validation:

```bash
CGO_ENABLED=1 go test -tags ce ./component -run '^TestModelComponent_Show'
CGO_ENABLED=1 go test -tags ce ./common/types
```

Both passed. Browser checks confirmed the administrator sees Summary, Files,
Community, and Settings for a pending model; Delete remains disabled until the
repository path is entered. Anonymous visitors do not receive the Settings tab.

To stop while preserving data:

```bash
docker compose -f compose.csghub.yaml stop
```

For a different public address, set `CSGHUB_PUBLIC_HOST` when recreating the
container so web, login, and storage URLs remain consistent. Use the same value
for subsequent Compose commands. `CSGHUB_EXTERNAL_URL` can additionally override
the web URL:

```bash
CSGHUB_PUBLIC_HOST=your-host docker compose -f compose.csghub.yaml up -d
```

This deployment provides the core model/dataset/repository hub. Kubernetes
configuration is required for inference, fine-tuning, evaluation, and Spaces.

References: [upstream repository](https://github.com/OpenCSGs/csghub),
[official deployment guide](https://opencsg.com/docs/en/csghub/101/install/docker/install),
[Community Edition Compose example](https://github.com/OpenCSGs/csghub-omnibus/blob/v2.7.0-ce/example/ce/docker-compose.yml).

## YOLO Object Detection Space

CSGHub serves the private `tungn197/yolo-object-detection` Space from a
dedicated Docker service on the Compose network. Its App tab uses the existing
CSGHub origin and checks the user's Space read permission before serving the
UI or accepting an image. The runtime uses CPU ONNX Runtime and publishes no
host port. Docker Compose manages the runtime lifecycle.

The `local-space-runtime.patch` changes resource selection and health reporting
only for the explicitly configured local Spaces. The `local7` image extends
`local4` with that server patch and the same-origin App route. To rebuild it,
apply the patch to the `local4` server source and build
`./cmd/csghub-server` with `CGO_ENABLED=1` and `-tags ce`. Place the binary
as `csghub-server-local-space` and a copy of `configure-local-space.py` in
`docker-data/csghub/local-space-build`, then run:

```bash
docker build -t mlops-csghub:v2.7.0-ce-local7 -f infra/csghub/Dockerfile.local-space docker-data/csghub/local-space-build
docker compose -f compose.csghub.yaml up -d --build
```

The Space repository contains the ONNX model via Git LFS. For a fresh build
from this checkout, place the downloaded `yolo12n.onnx` in
`infra/csghub/yolo-space/`. Changes to the Space repository need a Docker
image rebuild to reach the live app.

## LaTeX OCR Space

The private `tungn197/latex-ocr` Space uses RapidLaTeXOCR with ONNX Runtime CUDA.
It links to a CSGHub model repository with all three graphs, the tokenizer
and config, and a dataset of six typeset images paired with reference LaTeX.
It uses the same local Docker integration as the YOLO Space on port 3000.
The Compose service reserves GPU 1 by default. Set `CSGHUB_LATEX_GPU_DEVICE`
to select a different NVIDIA device by UUID.

To rebuild the OCR service, place the verified files from its model
repository in `infra/csghub/latex-space/weights/` and run
`docker compose -f compose.csghub.yaml up -d --build latex-space`.

When this installation has no registered Runner, the Create Space form can
create a repository without reserving compute. Starting the application still
requires a Runner or an explicitly configured local Docker runtime.
