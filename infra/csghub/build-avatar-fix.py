"""Build local CSGHub user-service fixes from the installed image's exact source."""

import os
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[2]
REVISION = "4354f80800b3e953a7f110572ebe94fd3daf8112"
BUILD = ROOT / "docker-data/csghub/avatar-build"
SOURCE = BUILD / "source"
RUNTIME = BUILD / "runtime"
API_RUNTIME = BUILD / "runtime-api"


def run(*args, cwd=SOURCE, env=None):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    RUNTIME.mkdir(exist_ok=True)
    API_RUNTIME.mkdir(exist_ok=True)
    if not SOURCE.exists():
        run("git", "clone", "https://github.com/OpenCSGs/csghub-server.git", str(SOURCE), cwd=ROOT)
    run("git", "checkout", "--detach", REVISION)
    for name in ["avatar-storage.patch", "model-settings-compat.patch", "catalog-import-guard.patch"]:
        patch = ROOT / "infra/csghub" / name
        if subprocess.run(["git", "apply", "--reverse", "--check", str(patch)], cwd=SOURCE, capture_output=True).returncode:
            run("git", "apply", "--check", str(patch))
            run("git", "apply", str(patch))
    go = shutil.which("go")
    if not go:
        raise SystemExit("Go 1.26 or newer is required")
    env = dict(os.environ, CGO_ENABLED="1", GOMAXPROCS="4")
    run(go, "test", "common/utils/common/url.go", "common/utils/common/url_test.go",
        "common/utils/common/avatar_storage_test.go", env=env)
    run(go, "test", "-tags", "ce", "./user/component", "-run",
        "TestUserComponent_(Get_|CanAdmin|UpdateByUUID)", env=env)
    run(go, "build", "-p", "4", "-o", str(RUNTIME / "csghub-user-local"),
        "./cmd/csghub-user-local", env=env)
    run("docker", "build", "-t", "mlops-csghub:v2.7.0-ce-local2", "-f",
        str(ROOT / "infra/csghub/Dockerfile.avatar"), str(RUNTIME), cwd=ROOT)
    run(go, "test", "-tags", "ce", "./component", "-run", "^TestModelComponent_Show", env=env)
    run(go, "test", "-tags", "ce", "./api/workflow/activity", "-run", "^TestSyncAsClient", env=env)
    run(go, "build", "-p", "4", "-o", str(API_RUNTIME / "csghub-server-local"),
        "./cmd/csghub-server", env=env)
    shutil.copyfile(ROOT / "infra/csghub/patch-model-tabs.py", API_RUNTIME / "patch-model-tabs.py")
    run("docker", "build", "-t", "mlops-csghub:v2.7.0-ce-local4", "-f",
        str(ROOT / "infra/csghub/Dockerfile.api-compat"), str(API_RUNTIME), cwd=ROOT)


if __name__ == "__main__":
    main()
