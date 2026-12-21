"""Assemble the Windows product; only the build workstation needs developer tools."""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def runner_rootfs(target):
    context = ROOT / "apps/desktop/windows-runner"
    image = subprocess.check_output(["docker", "build", "--quiet", str(context)], text=True).strip()
    container = subprocess.check_output(["docker", "create", image], text=True).strip()
    try:
        subprocess.run(["docker", "export", "--output", str(target), container], check=True)
    finally:
        subprocess.run(["docker", "rm", container], check=True)


def stage_frontend(standalone, destination):
    """Ship the traced files without following pnpm links to the build workstation."""
    product = standalone / "apps/web"
    if not product.is_dir():
        product = standalone
    shutil.copytree(
        product, destination,
        ignore=shutil.ignore_patterns("node_modules", ".env*", ".git", "cache", "leornian-pane-*"),
    )
    dependencies = standalone / "node_modules"
    store = dependencies / ".pnpm"
    if not store.is_dir():
        shutil.copytree(dependencies, destination / "node_modules")
        return

    # Next traces package files into the virtual store. Its Windows symlinks
    # point to the source checkout and cannot be distributed with the app.
    for modules in store.glob("*/node_modules"):
        for entry in modules.iterdir():
            packages = entry.iterdir() if entry.name.startswith("@") else (entry,)
            for package in packages:
                if package.is_symlink() or package.is_junction() or not package.is_dir():
                    continue
                target = destination / "node_modules" / package.relative_to(modules)
                if target.exists():
                    raise ValueError(f"Multiple versions in the standalone bundle: {target.name}")
                shutil.copytree(package, target)


def stage_backend(resources, packager):
    packager.python_runtime(resources / "python")
    with tempfile.TemporaryDirectory() as temporary:
        requirements = Path(temporary) / "production.txt"
        subprocess.run(["uv", "export", "--project", str(ROOT / "backend"), "--frozen",
                        "--no-dev", "--no-emit-project", "--format", "requirements-txt",
                        "--output-file", str(requirements)], stdout=subprocess.DEVNULL, check=True)
        subprocess.run(["uv", "pip", "install", "--python", sys.executable, "--target",
                        str(resources / "python/Lib/site-packages"), "--require-hashes",
                        "--link-mode", "copy", "-r", str(requirements)], check=True)
    packager.copy_tree(ROOT / "backend/src", resources / "backend/src")
    packager.copy_tree(ROOT / "backend/migrations", resources / "backend/migrations")
    packager.copy_tree(ROOT / "services/runner", resources / "runner")
    subprocess.run([resources / "python/python.exe", "-c",
                    "import deeptutor,sqlalchemy,psycopg,uvicorn,win32file;"
                    "from leornian.modules.execution import windows_process;"
                    "from leornian.entrypoints.workspace_exec import WorkspacePythonTool"],
                   check=True)


def package(output, postgres, frontend, archive, ports):
    if os.name != "nt" or sys.version_info[:2] != (3, 12):
        raise SystemExit("Build with Windows and the project's Python 3.12 environment.")
    if output.exists() or not output.is_relative_to(ROOT / ".local"):
        raise SystemExit("Choose a new folder under .local; existing files are not replaced.")
    product = frontend / "apps/web" if (frontend / "apps/web").is_dir() else frontend
    for file in (postgres / "bin/pg_ctl.exe", postgres / "bin/initdb.exe",
                 postgres / "bin/postgres.exe", product / "server.js",
                 product / ".next-leornian-native/BUILD_ID",
                 product / "public/leornian-pane/index.html"):
        if not file.is_file():
            raise SystemExit(f"Missing release input: {file}")
    values = ports.values()
    if len(set(values)) != len(ports) or not all(1024 <= port <= 65535 for port in values):
        raise SystemExit("Use distinct unprivileged loopback ports.")
    resources = output / "runtime"
    resources.mkdir(parents=True)
    spec = importlib.util.spec_from_file_location(
        "desktop_packager", Path(__file__).with_name("package-native.py"),
    )
    packager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packager)
    stage_backend(resources, packager)
    packager.copy_tree(postgres, resources / "postgres",
                       excluded=("data", "pgAdmin*", "StackBuilder*"))
    (resources / "node").mkdir()
    shutil.copy2(shutil.which("node"), resources / "node/node.exe")
    stage_frontend(frontend, resources / "frontend")
    if archive:
        shutil.copy2(archive, resources / "runner-rootfs.tar")
    else:
        runner_rootfs(resources / "runner-rootfs.tar")
    (resources / "runtime.json").write_text(json.dumps({
        "format": "leornian-desktop-v2", "ports": ports,
    }), encoding="utf8")
    tauri = ROOT / "apps/desktop/src-tauri"
    bootstrap = output / "bootstrap"
    packager.stage_bootstrap(bootstrap)
    resource_directory = Path(os.path.relpath(resources, tauri)).as_posix() + "/"
    configuration = {
        "build": {
            "beforeBuildCommand": "",
            "frontendDist": Path(os.path.relpath(bootstrap, tauri)).as_posix(),
        },
        "app": {"withGlobalTauri": True, "windows": [{
            "label": "main", "url": "local-setup.html", "title": "Leornian",
            "width": 1280, "height": 880, "minWidth": 640, "minHeight": 520,
        }], "security": {"capabilities": [{
            "identifier": "local-workspace", "windows": ["main"],
            "remote": {"urls": [f"http://127.0.0.1:{ports['frontend']}/*"]},
            "permissions": ["allow-local-services", "allow-choose-local-work",
                            "core:event:allow-listen", "core:event:allow-unlisten"],
        }]}},
        "bundle": {"active": True, "targets": ["nsis"],
                   "resources": {resource_directory: "runtime/"}},
    }
    (output / "tauri.product.json").write_text(json.dumps(configuration), encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-root", type=Path, required=True)
    parser.add_argument("--frontend", type=Path, default=ROOT /
                        "apps/web/.next-leornian-native/standalone")
    parser.add_argument("--runner-rootfs", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / ".local/windows-product")
    parser.add_argument("--api-port", type=int, default=8123)
    parser.add_argument("--frontend-port", type=int, default=5203)
    parser.add_argument("--database-port", type=int, default=5463)
    args = parser.parse_args()
    package(args.output.resolve(), args.postgres_root.resolve(), args.frontend.resolve(),
            args.runner_rootfs, {"api": args.api_port, "frontend": args.frontend_port,
                                 "database": args.database_port})
    print(args.output.resolve() / "tauri.product.json")


if __name__ == "__main__":
    main()
