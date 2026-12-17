"""Install a release wheel and exercise its CLI and HTTP server outside the checkout."""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


def _request(url: str, token: str, *, method: str = "GET", body: dict | None = None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = Request(
        url,
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=10) as response:
        payload = response.read()
        if "json" in response.headers.get("Content-Type", ""):
            return json.loads(payload)
        return payload


def smoke(wheel: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="aodev-wheel-smoke-") as temporary:
        temp = Path(temporary)
        venv = temp / "venv"
        work = temp / "outside-checkout"
        data = temp / "data"
        work.mkdir()
        data.mkdir()
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        cli = venv / ("Scripts/aodev.exe" if os.name == "nt" else "bin/aodev")
        subprocess.run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                str(wheel.resolve()),
            ],
            check=True,
        )

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        token = "wheel-smoke-token"
        env = os.environ.copy()
        env.update({"AODEV_TOKEN": token, "AODEV_DATA_DIR": str(data)})
        server = subprocess.Popen(
            [
                str(cli),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--data-dir",
                str(data),
            ],
            cwd=work,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError(f"installed aodev exited with status {server.returncode}")
                try:
                    index = urlopen(base + "/", timeout=2).read()
                    break
                except (URLError, TimeoutError):
                    time.sleep(0.25)
            else:
                raise TimeoutError("installed server did not become ready")
            if b"<html" not in index.lower():
                raise RuntimeError("packaged WebUI index was not served")
            import re

            asset = re.search(rb'(?:src|href)="([^"]+\.(?:js|css))"', index)
            if asset is None:
                raise RuntimeError("no frontend asset reference was found in the WebUI index")
            asset_path = asset.group(1).decode()
            response = urlopen(base + asset_path, timeout=10)
            if response.status != 200 or not response.read(1):
                raise RuntimeError("referenced frontend asset was not served")
            session = _request(
                base + "/v1/sessions",
                token,
                method="POST",
                body={"system_prompt": "", "backend_id": "stub"},
            )
            turn = _request(
                f"{base}/v1/sessions/{session['id']}/turns",
                token,
                method="POST",
                body={"text": "Reply briefly."},
            )
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                result = _request(f"{base}/v1/sessions/{session['id']}/turns/{turn['id']}", token)
                if result.get("status") in {"finished", "failed", "cancelled"}:
                    break
                time.sleep(0.2)
            if result.get("status") != "finished":
                raise RuntimeError(f"stub HTTP turn did not complete: {result}")
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    smoke(args.wheel)
    print("installed wheel smoke check: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
