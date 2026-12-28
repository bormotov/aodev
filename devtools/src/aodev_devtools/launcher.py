"""Supervise the local server and, in development, Vite."""

from __future__ import annotations

import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

from aodev_devtools.ui_build import ensure_ui_build

TIMEOUT = 30.0


class _BuildInterrupted(BaseException):
    pass


def _output(name: str, stream: object, lines: queue.Queue[tuple[str, str]]) -> None:
    for line in stream:  # type: ignore[attr-defined]
        lines.put((name, line.rstrip()))


def _start(
    name: str, args: list[str], cwd: Path, lines: queue.Queue, env: dict | None = None
) -> subprocess.Popen:
    child = subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        start_new_session=True,
    )
    reader = threading.Thread(target=_output, args=(name, child.stdout, lines), daemon=True)
    child._aodev_output_reader = reader  # type: ignore[attr-defined]
    child._aodev_process_name = name  # type: ignore[attr-defined]
    reader.start()
    return child


def _print_output(name: str, line: str) -> None:
    prefix = f"[{name}]"
    if sys.stderr.isatty() and "NO_COLOR" not in os.environ:
        prefix = f"\033[36m{prefix}\033[0m"
    print(f"{prefix} {line}", file=sys.stderr, flush=True)


def _flush_exited_output(
    children: list[subprocess.Popen], lines: queue.Queue
) -> list[tuple[str, str]]:
    flushed: list[tuple[str, str]] = []
    for child in children:
        if child.poll() is not None:
            reader = getattr(child, "_aodev_output_reader", None)
            if reader is not None:
                reader.join(timeout=0.5)
    while True:
        try:
            name, line = lines.get_nowait()
        except queue.Empty:
            return flushed
        # The launcher normally withholds login URLs until health checks pass.
        # Never leak a bearer token while draining output after a failed start.
        if not _is_url_output(line):
            _print_output(name, line)
            flushed.append((name, line))
    return flushed


def _is_url_output(line: str) -> bool:
    return "http://" in line or "https://" in line


def _stop(children: list[subprocess.Popen]) -> None:
    for child in children:
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 3
    for child in children:
        try:
            child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    for child in children:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    for child in children:
        child.wait()


def _available(port: int, option: str) -> None:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise RuntimeError(f"Port {port} is busy; change it with {option}.") from exc


def launch(args: object, root: Path, forwarded: list[str]) -> int:
    children: list[subprocess.Popen] = []
    lines: queue.Queue[tuple[str, str]] = queue.Queue()
    recent_output: dict[str, deque[str]] = {}
    interrupted = 0
    building = False

    def on_signal(signum: int, frame: object) -> None:
        nonlocal interrupted
        interrupted = signum
        if building:
            raise _BuildInterrupted

    old_handlers = {sig: signal.signal(sig, on_signal) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        if args.command == "up" and not getattr(args, "ui_build_done", False):
            building = True
            ensure_ui_build(root, rebuild=args.rebuild)
            building = False
        if args.port:
            _available(args.port, "--port")
        vite_port = int(os.environ.get("AODEV_VITE_PORT", "5173"))
        if args.command == "dev":
            _available(vite_port, "AODEV_VITE_PORT")
        server = ["aodev", "serve"]
        for flag in ("port", "db"):
            value = getattr(args, flag)
            if value is not None:
                server.extend([f"--{flag}", str(value)])
        for value in getattr(args, "config", []) or []:
            server.extend(["--config", str(value)])
        if args.command == "up":
            server.extend(["--web-dir", str(root / "web/dist")])
        server.extend(forwarded)
        children.append(_start("api", server, root, lines))
        deadline = time.monotonic() + TIMEOUT
        login_url = None
        vite_started = False
        announced = False
        while not interrupted:
            for child in children:
                if child.poll() is not None:
                    name = getattr(child, "_aodev_process_name", "child")
                    for output_name, line in _flush_exited_output(children, lines):
                        if not _is_url_output(line):
                            recent_output.setdefault(output_name, deque(maxlen=8)).append(line)
                    details = recent_output.get(name)
                    detail = (
                        f" Recent {name} output: {' | '.join(list(details)[-4:])}"
                        if details
                        else " The process produced no diagnostic output."
                    )
                    raise RuntimeError(
                        f"The {name} process exited unexpectedly ({child.returncode}).{detail}"
                    )
            try:
                name, line = lines.get(timeout=0.1)
                if name == "api" and line.startswith("http://"):
                    login_url = line
                else:
                    _print_output(name, line)
                    if not _is_url_output(line):
                        recent_output.setdefault(name, deque(maxlen=8)).append(line)
            except queue.Empty:
                pass
            if login_url and not announced:
                parts = urlsplit(login_url)
                api_origin = f"{parts.scheme}://{parts.netloc}"
                try:
                    with urllib.request.urlopen(api_origin + "/v1/info", timeout=0.3) as response:
                        ready = response.status == 200
                except (OSError, urllib.error.URLError):
                    ready = False
                if ready and args.command == "dev" and not vite_started:
                    env = os.environ.copy()
                    env["AODEV_API_ORIGIN"] = api_origin
                    children.append(
                        _start(
                            "vite",
                            [
                                "pnpm",
                                "dev",
                                "--host",
                                "127.0.0.1",
                                "--port",
                                str(vite_port),
                                "--strictPort",
                            ],
                            root / "web",
                            lines,
                            env,
                        )
                    )
                    vite_started = True
                if ready and args.command == "dev":
                    try:
                        with urllib.request.urlopen(
                            f"http://127.0.0.1:{vite_port}/", timeout=0.3
                        ) as response:
                            ready = response.status == 200
                    except (OSError, urllib.error.URLError):
                        ready = False
                if ready:
                    url = (
                        login_url
                        if args.command == "up"
                        else f"http://127.0.0.1:{vite_port}/"
                        + (f"#{parts.fragment}" if parts.fragment else "")
                    )
                    print(url, file=sys.stderr, flush=True)
                    if not args.no_open:
                        try:
                            opened = webbrowser.open(url)
                        except (OSError, webbrowser.Error):
                            opened = False
                        if not opened:
                            print("Could not open browser; use the printed URL.", file=sys.stderr)
                    announced = True
            if not announced and time.monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for services to become ready.")
        return 128 + interrupted
    except _BuildInterrupted:
        return 128 + interrupted
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"launcher: {exc}", file=sys.stderr)
        return 1
    finally:
        _stop(children)
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
