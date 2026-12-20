"""Windows distribution: native workspace services, opt-in WSL runner."""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from contextlib import ExitStack
from multiprocessing.connection import Client, Listener
from pathlib import Path
from tempfile import NamedTemporaryFile

from leornian.bootstrap.desktop_engine import prepare_engine, stop_engine
from leornian.bootstrap.local_services import LocalServices
from leornian.bootstrap.wsl_install import request_wsl_install

MODULE = "leornian.bootstrap.product_desktop"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
QUEUES = {"worker": "leornian.foreground", "material-worker": "leornian.materials,leornian"}


class Desktop:
    def __init__(self, resources, state):
        self.root = LocalServices._path(resources)
        self.state = LocalServices._path(state)
        manifest = json.loads((self.root / "runtime.json").read_text(encoding="utf8"))
        if manifest.get("format") != "leornian-desktop-v2":
            raise RuntimeError("请使用包含新版工作区运行资源的 Leornian 发行包。")
        self.ports = manifest["ports"]
        self.python = self.root / "python/python.exe"
        self.pg = self.root / "postgres/bin"
        self.data = self.state / "database"
        self.processes = {}
        self.windows = set()
        self.front = f"http://127.0.0.1:{self.ports['frontend']}"
        self.api = f"http://127.0.0.1:{self.ports['api']}"
        self.pipe = rf"\\.\pipe\leornian-workspace-{self.ports['frontend']}"

    def secrets(self):
        return LocalServices._environment(self)

    def environment(self, secrets):
        database = f"127.0.0.1:{self.ports['database']}/postgres"
        login = "leornian:" + secrets["LEORNIAN_POSTGRES_PASSWORD"] + "@"
        return {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1",
            "LEORNIAN_DATABASE_URL": f"postgresql://{login}{database}",
            "LEORNIAN_BROKER_URL": f"sqla+postgresql+psycopg://{login}{database}",
            "LEORNIAN_RUNNER_TOKEN": secrets["LEORNIAN_RUNNER_TOKEN"],
            "LEORNIAN_MODEL_ENABLED": "false", "LEORNIAN_MODEL_CONFIGURATION_MODE": "user",
            "LEORNIAN_CREDENTIAL_MASTER_FILE": "",
            "LEORNIAN_MATERIAL_STORAGE_DIR": str(self.state / "materials"),
            "DEEPTUTOR_HOME": str(self.state / "workspace"),
            "LEORNIAN_WORKSPACE_OWNER_FILE": str(self.state / "owner/workspace/identity.json"),
            "AUTH_ENABLED": "false", "DEEPTUTOR_SANDBOX_ALLOW_SUBPROCESS": "false",
            "DEEPTUTOR_SANDBOX_RUNNER_URL": "",
            "BACKEND_PORT": str(self.ports["api"]), "FRONTEND_PORT": str(self.ports["frontend"]),
            "LEORNIAN_LOCAL_STATE_DIRECTORY": str(self.state),
        }

    def spawn(self, name, command, environment):
        with (self.state / f"{name}.log").open("ab") as output:
            return subprocess.Popen(
                command, env=environment, cwd=self.state, stdin=subprocess.DEVNULL,
                stdout=output, stderr=subprocess.STDOUT, creationflags=FLAGS,
            )

    def start_postgres(self, secrets):
        if not (self.data / "PG_VERSION").is_file():
            with NamedTemporaryFile(dir=self.state, delete_on_close=False) as password:
                password.write((secrets["LEORNIAN_POSTGRES_PASSWORD"] + "\n").encode())
                password.close()
                self.run_checked([
                    self.pg / "initdb.exe", "-D", self.data, "-U", "leornian",
                    "--auth=scram-sha-256", "--encoding=UTF8", "--no-locale",
                    "--pwfile", password.name,
                ])
        self.run_checked([
            self.pg / "pg_ctl.exe", "-D", self.data, "-l", self.state / "postgres.log",
            "-o", f"-h 127.0.0.1 -p {self.ports['database']}", "-w", "start",
        ])

    def run_checked(self, command, *, env=None):
        with (self.state / "startup.log").open("ab") as log:
            result = subprocess.run(command, env=env, stdout=log, stderr=log, timeout=120,
                                    stdin=subprocess.DEVNULL, creationflags=FLAGS)
        if result.returncode:
            raise RuntimeError(
                f"{Path(command[0]).name} 未完成操作，请查看 {self.state}/startup.log"
            )

    def wait_http(self, url, name):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and self.processes[name].poll() is None:
            try:
                with urllib.request.urlopen(url, timeout=2) as response:
                    if response.status == 200:
                        return
            except OSError:
                pass
            time.sleep(.25)
        raise RuntimeError(f"{name} 未就绪，请查看 {self.state}/{name}.log")

    def start_workspace(self, cleanup, secrets):
        for port in self.ports.values():
            if LocalServices._listening(port):
                raise RuntimeError(f"本机端口 {port} 已占用，没有接管其他服务。")
        self.start_postgres(secrets)
        cleanup.callback(self.run_checked, [self.pg / "pg_ctl.exe", "-D", self.data,
                                             "-m", "fast", "-w", "stop"])
        environment = self.environment(secrets)
        self.run_checked([self.python, "-m", "leornian.platform.migrate"], env=environment)
        self.run_checked([self.python, "-m", MODULE, "declare-queues"], env=environment)
        (self.state / "workspace.stop").unlink(missing_ok=True)
        cleanup.callback(self.stop_children)
        for name in ("api", *QUEUES, "relay"):
            self.processes[name] = self.spawn(name, [self.python, "-m", MODULE, name], environment)
        self.wait_http(self.api + "/health/ready", "api")
        bridge = (self.state / "workspace/.course-bridge-key").read_text(encoding="ascii").strip()
        self.processes["frontend"] = self.spawn(
            "frontend", [self.root / "node/node.exe", self.root / "frontend/server.js"],
            {**os.environ, "NODE_ENV": "production", "NEXT_TELEMETRY_DISABLED": "1",
             "HOSTNAME": "127.0.0.1", "PORT": str(self.ports["frontend"]),
             "LEORNIAN_WORKSPACE_KEY": bridge, "LEORNIAN_API_URL": self.api,
             "LEORNIAN_PROJECT_ROOT": str(self.root),
             "LEORNIAN_DT_STATE": str(self.state / "owner"),
             "LEORNIAN_RUNNER_LOCATION_FILE": str(self.state / "runner-location.json")},
        )
        self.wait_http(self.front + "/leornian/first-run", "frontend")

    def start_runner(self, secrets, *, allow_import):
        prepare_engine(self.root, self.state, allow_import=allow_import)
        if not self.alive("controller"):
            (self.state / "controller.stop").unlink(missing_ok=True)
            environment = {
                **os.environ, "LEORNIAN_PACKAGED_WSL": "1",
                "LEORNIAN_RUNNER_TOKEN": secrets["LEORNIAN_RUNNER_TOKEN"],
                "LEORNIAN_RUNNER_API": self.api,
                "LEORNIAN_RUNNER_CACHE_DIRECTORY": str(self.state / "environments"),
                "LEORNIAN_RUNNER_STOP_FILE": str(self.state / "controller.stop"),
                "LEORNIAN_RUNNER_LOCATION_FILE": str(self.state / "runner-location.json"),
                "LEORNIAN_RUNNER_RECIPE_DIRECTORY": str(self.root / "runner"),
            }
            self.processes["controller"] = self.spawn(
                "controller", [self.python, self.root / "runner/controller.py"], environment,
            )
        (self.state / "runner-enabled").touch()

    def alive(self, name):
        process = self.processes.get(name)
        return process is not None and process.poll() is None

    def status(self):
        return {
            "application": "ready" if all(self.alive(name) for name in (
                "api", *QUEUES, "relay", "frontend",
            )) else "stopped",
            "frontend_url": self.front + "/chat",
            "controller": "running" if self.alive("controller") else "stopped",
        }

    def stop_children(self):
        (self.state / "controller.stop").touch()
        controller = self.processes.get("controller")
        if controller:
            controller.wait()
        (self.state / "workspace.stop").touch()
        for name, process in self.processes.items():
            if name == "frontend" and process.poll() is None:
                process.terminate()
            process.wait()
        if controller:
            stop_engine(self.state)

    def serve(self):
        import msvcrt

        secrets = self.secrets()
        with ExitStack() as cleanup:
            lock = cleanup.enter_context((self.state / "workspace.lock").open("a+b"))
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            listener = cleanup.enter_context(Listener(self.pipe, family="AF_PIPE",
                                            authkey=bytes.fromhex(secrets["LEORNIAN_RUNNER_TOKEN"])))
            self.start_workspace(cleanup, secrets)
            if (self.state / "runner-enabled").is_file():
                try:
                    self.start_runner(secrets, allow_import=False)
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    pass
            from multiprocessing import AuthenticationError
            while True:
                try:
                    connection = listener.accept()
                except (AuthenticationError, EOFError, BrokenPipeError):
                    continue
                with connection as client:
                    action, _, pid = client.recv_bytes(32).partition(b":")
                    try:
                        shutdown = action == b"stop"
                        if action == b"start" and pid:
                            self.windows.add(int(pid))
                        elif action == b"release" and pid:
                            self.windows.discard(int(pid))
                            self.windows = {window for window in self.windows
                                            if LocalServices._alive(window)}
                            shutdown = not self.windows
                        elif action == b"prepare_runner":
                            self.start_runner(secrets, allow_import=True)
                        elif action not in {b"start", b"status", b"stop"}:
                            raise RuntimeError("不支持的本机操作。")
                        status = self.status()
                        if shutdown:
                            status["application"] = "stopping"
                        client.send_bytes(json.dumps(status).encode())
                        if shutdown:
                            return
                    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                        client.send_bytes(json.dumps({"error": str(error)}).encode())

    def request(self, action, client_pid=None):
        key = bytes.fromhex(self.secrets()["LEORNIAN_RUNNER_TOKEN"])

        def connect():
            return Client(self.pipe, family="AF_PIPE", authkey=key)

        try:
            client = connect()
        except FileNotFoundError:
            if action != "start":
                if action in {"status", "stop", "release"}:
                    return self.status()
                raise RuntimeError("请先启动学习空间。") from None
            daemon = self.spawn(
                "desktop", [self.python, "-m", MODULE, "serve", "--resources", self.root,
                            "--state", self.state], os.environ,
            )
            deadline = time.monotonic() + 30
            while True:
                try:
                    client = connect()
                    break
                except FileNotFoundError:
                    if daemon.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError(
                            f"本机工作区未启动，请查看 {self.state}/desktop.log"
                        ) from None
                    time.sleep(.2)
        with client:
            message = action
            if client_pid and action in {"start", "release"}:
                message = f"{action}:{client_pid}"
            client.send_bytes(message.encode("ascii"))
            if not client.poll(420):
                raise RuntimeError("操作仍未返回，请重新检查状态，不要重复安装。")
            result = json.loads(client.recv_bytes(8192))
        if "error" in result:
            raise RuntimeError(result["error"])
        return result


def unit(name):
    if name == "declare-queues":
        from leornian.entrypoints.worker import app
        with app.connection_for_write() as connection:
            for queue in ("leornian.foreground", "leornian.materials", "leornian"):
                connection.default_channel.queue_declare(queue=queue, durable=True)
        return
    state = Path(os.environ["LEORNIAN_LOCAL_STATE_DIRECTORY"])
    stopped = threading.Event()
    if name == "api":
        import uvicorn
        server = uvicorn.Server(uvicorn.Config("leornian.entrypoints.api:app", host="127.0.0.1",
                                               port=int(os.environ["BACKEND_PORT"])))
        run = server.run
        def stop():
            server.should_exit = True
    elif name == "relay":
        from leornian.platform.relay import main as relay
        def run():
            relay(stopped)
        stop = stopped.set
    else:
        from celery.worker import state as worker_state
        from leornian.entrypoints.worker import app
        def run():
            app.worker_main([
                "worker", "--pool=threads", "--concurrency=2", f"--queues={QUEUES[name]}",
                "--without-gossip", "--without-mingle", "--without-heartbeat",
                f"--hostname={name}@leornian", "--loglevel=INFO",
            ])

        def stop():
            worker_state.should_stop = 0

    def watch():
        while not stopped.wait(.4):
            if (state / "workspace.stop").exists():
                stop()
                return
    threading.Thread(target=watch, daemon=True).start()
    try:
        run()
    finally:
        stopped.set()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=[
        "start", "status", "stop", "release", "serve", "prepare_runner", "enable_wsl",
        "declare-queues", "api", "relay", *QUEUES,
    ])
    parser.add_argument("--resources", type=Path)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--client-pid", type=int)
    options = parser.parse_args()
    if options.action == "enable_wsl":
        try:
            print(json.dumps(request_wsl_install()))
        except (OSError, RuntimeError) as error:
            print(json.dumps({"error": str(error)}))
            sys.exit(1)
        return
    if options.action in {"declare-queues", "api", "relay", *QUEUES}:
        unit(options.action)
        return
    directory = options.state or os.getenv("LEORNIAN_LOCAL_STATE_DIRECTORY") or (
        Path(os.environ["LOCALAPPDATA"]) / "Leornian" / "workspace-desktop"
    )
    try:
        desktop = Desktop(options.resources, directory)
        if options.action == "serve":
            desktop.serve()
        else:
            print(json.dumps(desktop.request(options.action, options.client_pid)))
    except (OSError, EOFError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error) or "本机服务已退出，请检查启动日志。"}))
        sys.exit(1)


if __name__ == "__main__":
    main()
