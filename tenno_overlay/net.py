"""Public JSON sources. Use the OS TLS stack on Windows."""
import json
import os
import subprocess
import urllib.request
from pathlib import Path


def fetch(request, timeout, *, html=False):
    curl = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/curl.exe"
    if os.name == "nt" and curl.is_file():
        args = [str(curl), "-q", "-fsSL", "--proto", "=https", "--max-time", str(timeout)]
        for key, value in request.header_items():
            args += ["-H", f"{key}: {value}"]
        try:
            proc = subprocess.run([*args, "--", request.full_url], capture_output=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW, timeout=timeout+3)
        except subprocess.TimeoutExpired as exc:
            raise OSError("Истекло время ожидания сервера") from exc
        if proc.returncode:
            raise OSError(proc.stderr.decode("utf8", "replace")[:200])
        return proc.stdout.decode("utf8","replace") if html else json.loads(proc.stdout)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf8","replace") if html else json.load(response)
