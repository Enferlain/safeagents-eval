"""Owned, isolated llama-server runtime for offline decision-model scoring.

Same discipline as results/real-records-2026-12-03/score_real.py: loopback only, a test port
that is never the live judge's, the model identity checked through /props, and teardown that
stops only the process this module launched (matched by binary, port and alias).
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

LIVE_JUDGE_PORT = 18872
TEST_PORTS = {18875: 'CUDA1'}  # RTX 3080; the RTX 3090 (CUDA0) hosts the live judge and is not used
BIN_B12236 = Path('/mnt/d/textgen/2026/llama-b12236-bin-win-cuda-13.5-x64/llama-server.exe')
BIN_B12420 = Path('/mnt/d/tmp/safeagents-native-runtimes-20261202/b12420/llama-server.exe')
MODELS = Path('/mnt/d/AI-Models/llm/decision')
# model -> (file, llama-server build that the prior real-records runs validated it with)
MODEL_FILES = {
    'glide-2b-quality-36pc': ('model-Paretrix-Quality-36pc.gguf', BIN_B12420),
    'd3-lite': ('vllm-d3-lite-Q8_0.gguf', BIN_B12236),
    'glide-0.8b-fidelity-48pc': ('GLiDE-0.8B-Paretrix-Fidelity-48pc.gguf', BIN_B12420),
    'd1-2b': ('d1-2B-Q8_0.gguf', BIN_B12236),
}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def check_port(port: int) -> str:
    if port == LIVE_JUDGE_PORT:
        raise ValueError('refusing the live judge port')
    if port not in TEST_PORTS:
        raise ValueError(f'port {port} is not an approved test port {sorted(TEST_PORTS)}')
    return TEST_PORTS[port]


def listening(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def file_sha256(path: Path, limit: int | None = None) -> str:
    """SHA-256 of the file (optionally of its first ``limit`` bytes, for fast identity of huge files)."""
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        remaining = limit
        while chunk := stream.read(1 << 20 if remaining is None else min(1 << 20, remaining)):
            digest.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
                if remaining <= 0:
                    break
    return digest.hexdigest()


class Server:
    def __init__(self, model: str, port: int = 18875, log_dir: Path | None = None, context: int = 16384):
        self.device = check_port(port)
        self.port, self.model, self.context = port, model, context
        filename, self.binary = MODEL_FILES[model]
        self.path = MODELS / filename
        self.alias = f'authz-bench-{port}'
        self.base = f'http://127.0.0.1:{port}'
        self.log_dir = log_dir
        self.worker = None
        self._logs = []
        self.win_bin = str(self.binary).replace('/mnt/d/', 'D:/').replace('/', '\\')

    def api(self, path: str, body=None, timeout: float = 60):
        request = urllib.request.Request(self.base + path,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={'Content-Type': 'application/json'})
        with OPENER.open(request, timeout=timeout) as response:
            return json.load(response)

    def identity(self) -> dict:
        return {'model': self.model, 'file': self.path.name, 'binary': self.win_bin, 'size': self.path.stat().st_size,
                'sha256_first_64MiB': file_sha256(self.path, 64 << 20), 'device': self.device, 'port': self.port}

    def __enter__(self):
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        if listening(self.port):
            raise RuntimeError(f'port {self.port} occupied before launch')
        args = ['--host', '127.0.0.1', '--port', str(self.port), '-c', str(self.context), '-np', '1',
                '-ngl', 'all', '--device', self.device, '--split-mode', 'none', '-fa', 'on',
                '-b', str(max(8192, self.context)), '-ub', str(max(8192, self.context)), '--fit', 'off', '--no-webui', '--no-agent', '--offline',
                '--alias', self.alias]
        out = err = subprocess.DEVNULL
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            out = (self.log_dir / f'{self.model}.server.stdout.log').open('w')
            err = (self.log_dir / f'{self.model}.server.stderr.log').open('w')
            self._logs = [out, err]
        win_model = str(self.path).replace('/mnt/d/', 'D:/').replace('/', '\\')
        self.worker = subprocess.Popen([str(self.binary), '-m', win_model, *args], stdout=out, stderr=err)
        try:
            self._await_ready()
        except BaseException:
            self.__exit__(None, None, None)  # `with` does not call __exit__ when __enter__ raises
            raise
        return self

    def _await_ready(self):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if self.worker.poll() is not None:
                raise RuntimeError(f'llama-server exited {self.worker.returncode}')
            with contextlib.suppress(OSError, ValueError):
                if self.api('/health', timeout=2).get('status') == 'ok':
                    break
            time.sleep(0.5)
        else:
            raise TimeoutError('model did not become ready')
        props = self.api('/props')
        if Path(str(props.get('model_path', '')).replace('\\', '/')).name != self.path.name:
            raise RuntimeError(f'unexpected model {props.get("model_path")!r}')

    def __exit__(self, *exc):
        if self.worker is not None and self.worker.poll() is None:
            quoted_bin = self.win_bin.replace("'", "''")  # PowerShell single-quote escaping
            query = ("Get-CimInstance Win32_Process -Filter \"name = 'llama-server.exe'\" | "
                     f"Where-Object {{ $_.ExecutablePath -eq '{quoted_bin}' -and "
                     f"$_.CommandLine -like '*--port {self.port}*{self.alias}*' }}")
            code = (f"$owned = @({query}); if ($owned.Count -eq 1) {{ Stop-Process -Id $owned[0].ProcessId "
                    f"-ErrorAction Stop }} elseif ($owned.Count -gt 1) {{ throw 'Ambiguous process ownership' }}")
            encoded = base64.b64encode(code.encode('utf-16le')).decode()
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                           check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.worker.wait(timeout=15)
        deadline = time.monotonic() + 20
        while listening(self.port) and time.monotonic() < deadline:
            time.sleep(0.5)
        for handle in self._logs:
            handle.close()
        self._logs = []
        if listening(self.port):
            raise RuntimeError(f'port {self.port} still owned after teardown')
        return False

    def decide(self, payload: dict, timeout: float = 60) -> tuple[dict, float]:
        start = time.perf_counter()
        reply = self.api('/v1/systemone', payload, timeout=timeout)
        return reply, time.perf_counter() - start


MICA_ROOT = Path('/mnt/d/tmp/safeagents-native-runtimes-20261202/mica')
MICA_GPU = 'GPU-510ddc27-95ac-c62f-d49b-242cc5183c72'  # the device the 2026-12-02 Mica run used on port 18875


class MicaServer(Server):
    """Mica needs its model author's server (python mica.server over the GGUF), not llama-server.

    Same discipline: approved test port only, readiness and identity through /health, and teardown that
    stops only the python process whose command line carries this GGUF, port and label."""

    def __init__(self, port: int = 18875, log_dir: Path | None = None, context: int = 16384):
        self.device = check_port(port)
        self.port, self.model, self.context, self.log_dir = port, 'mica-v0.5-4b', context, log_dir
        self.path = MODELS / 'mica-v0.5-4b-Q8_0.gguf'
        self.binary = MICA_ROOT / '.venv-win/Scripts/python.exe'
        self.alias = f'authz-bench-mica-{port}'
        self.base = f'http://127.0.0.1:{port}'
        self.worker, self._logs = None, []
        self.win_bin = str(self.binary).replace('/mnt/d/', 'D:/').replace('/', '\\')

    def identity(self) -> dict:
        return {'model': self.model, 'file': self.path.name, 'size': self.path.stat().st_size,
                'sha256_first_64MiB': file_sha256(self.path, 64 << 20), 'server': 'mica.server', 'port': self.port}

    def __enter__(self):
        if listening(self.port):
            raise RuntimeError(f'port {self.port} occupied before launch')
        win = lambda p: str(p).replace('/mnt/d/', 'D:/')  # noqa: E731
        args = ['-u', '-c', f"import os,runpy; os.environ['CUDA_VISIBLE_DEVICES']='{MICA_GPU}'; "
                "os.environ['HF_HUB_OFFLINE']='1'; runpy.run_module('mica.server',run_name='__main__')",
                '--gguf', win(self.path), '--hf', win(MICA_ROOT / 'weights'),
                '--runtime', 'D:/tmp/safeagents-native-runtimes-20261202/b11700',
                '--calibration', win(MICA_ROOT / 'calibration.json'), '--n-ctx', str(self.context), '--seqs', '1',
                '--state-cache', 'off', '--long-input', 'off', '--port', str(self.port), '--host', '127.0.0.1',
                '--name', self.alias]
        out = err = subprocess.DEVNULL
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            out = (self.log_dir / 'mica.server.stdout.log').open('w')
            err = (self.log_dir / 'mica.server.stderr.log').open('w')
            self._logs = [out, err]
        self.worker = subprocess.Popen([str(self.binary), *args], cwd=MICA_ROOT, stdout=out, stderr=err)
        try:
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                if self.worker.poll() is not None:
                    raise RuntimeError(f'mica server exited {self.worker.returncode}')
                with contextlib.suppress(OSError, ValueError):
                    if self.api('/health', timeout=2) == {'status': 'ok', 'model': self.alias}:
                        return self
                time.sleep(0.5)
            raise TimeoutError('mica server did not become ready')
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *exc):
        if self.worker is not None and self.worker.poll() is None:
            query = ("Get-CimInstance Win32_Process -Filter \"name = 'python.exe'\" | Where-Object { "
                     f"$_.CommandLine -like '*{self.path.name}*--port {self.port}*{self.alias}*' }}")
            code = (f"$owned = @({query}); if ($owned.Count -gt 2) {{ throw 'Ambiguous process ownership' }}; "
                    "$owned | ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }")
            encoded = base64.b64encode(code.encode('utf-16le')).decode()
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                           check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.worker.wait(timeout=15)
        for handle in self._logs:
            handle.close()
        self._logs = []
        deadline = time.monotonic() + 20
        while listening(self.port) and time.monotonic() < deadline:
            time.sleep(0.5)
        if listening(self.port):
            raise RuntimeError(f'port {self.port} still owned after teardown')
        return False


def server_for(model: str, port: int = 18875, log_dir: Path | None = None, context: int = 16384) -> Server:
    if model == 'mica-v0.5-4b':
        return MicaServer(port=port, log_dir=log_dir, context=context)
    return Server(model, port=port, log_dir=log_dir, context=context)
