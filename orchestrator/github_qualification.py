"""Read-only, isolated HTTPS exercise. No real GitHub endpoint or credentials."""

import json
import os
import re
import socketserver
import ssl
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import github_read as api
from .github_read import Denied, require

ADDRESS = "127.0.0.1"
LIMIT = 256 * 1024
SAMPLE = "synthetic-loopback-only"
REDIRECTS = (301, 302, 303, 307, 308)


def environment() -> dict:
    """Build a fresh child environment. No inherited curl, proxy or token settings."""
    if os.name == "nt":
        import ctypes
        folder = ctypes.create_unicode_buffer(512)
        require(0 < ctypes.windll.kernel32.GetWindowsDirectoryW(folder, 512) < 512, "system_path")
        return {"SystemRoot": folder.value, "WINDIR": folder.value}
    return {"LANG": "C"}


def binary(name: str) -> str:
    if os.name == "nt":
        system = Path(environment()["SystemRoot"]) / "System32"
        path = system / "curl.exe" if name == "curl" else Path("C:/Program Files/Git/usr/bin/openssl.exe")
    else:
        path = Path("/usr/bin") / name
    require(path.is_file(), name + "_unavailable")
    return str(path)


def check_curl() -> str:
    result = subprocess.run([binary("curl"), "-q", "--version"], cwd=tempfile.gettempdir(),
                            env=environment(), capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
    match = re.match(rb"curl (\d+)\.(\d+)\.(\d+)", result.stdout)
    require(result.returncode == 0 and match is not None, "curl_unavailable")
    numbers = tuple(map(int, match.groups()))
    require(numbers >= (8, 3, 0), "curl_too_old")
    return ".".join(map(str, numbers))


def certificate(folder: Path) -> tuple[ssl.SSLContext, Path]:
    """Use only ephemeral test material. Never install a trust anchor."""
    cert, private = folder / "fixture.crt", folder / "ephemeral.fixture"
    config = folder / "fixture.cnf"
    config.write_text("[req]\ndistinguished_name=subject\n[subject]\n", encoding="ascii")
    result = subprocess.run([
        binary("openssl"), "req", "-new", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-config", str(config), "-days", "1", "-subj", "/CN=localhost",
        "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
        "-addext", "basicConstraints=critical,CA:TRUE",
        "-out", str(cert), "-keyout", str(private),
    ], cwd=folder, env=environment(), timeout=15, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    require(result.returncode == 0, "fixture_tls_setup")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, private)
    return context, cert


def documents() -> dict:
    repo = dict(id=101, full_name="synthetic-example/private-fixture", private=True,
                visibility="private", archived=False, disabled=False, fork=False)
    head, tip, previous, merge = (letter * 40 for letter in "abcd")
    return {
        api.ROOT: repo,
        api.SOURCE_REF: {"ref": "refs/heads/topic", "object": {"type": "commit", "sha": head}},
        api.BASE_REF: {"ref": "refs/heads/main", "object": {"type": "commit", "sha": tip}},
        api.COMMIT: {"sha": head},
        api.PULL: dict(number=17, state="closed", merged=True, merge_commit_sha=merge,
                       merged_at="2026-01-02T03:04:05Z",
                       head=dict(repo=repo.copy(), ref="topic", sha=head),
                       base=dict(repo=repo.copy(), ref="main", sha=previous)),
        api.COMPARE: dict(status="ahead", behind_by=0, ahead_by=3, total_commits=3,
                          base_commit={"sha": head}, merge_base_commit={"sha": head},
                          commits=[{"sha": previous},
                                   {"sha": merge, "parents": [{"sha": previous}, {"sha": head}]},
                                   {"sha": tip, "parents": [{"sha": merge}]}]),
    }


class Server(ThreadingHTTPServer):
    def server_bind(self):
        # Skip reverse DNS in HTTPServer.server_bind.
        socketserver.TCPServer.server_bind(self)

    def handle_error(self, request, client_address):
        # Negative probes can close their socket before the response is complete.
        pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        server = self.server
        server.hits += 1
        if self.headers.get_all("Authorization") != ["Bearer " + SAMPLE]:
            server.bad_auth += 1
            self.send_error(401)
            return
        if self.path not in api.ROUTES:
            self.send_error(404)
            return
        body = server.body if server.body is not None else json.dumps(documents()[self.path]).encode()
        self.send_response(server.code)
        if server.location:
            self.send_header("Location", server.location)
        self.send_header("Content-Type", "application/json")
        if not server.unbounded:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def server(context):
    with Server((ADDRESS, 0), Handler) as instance:
        instance.socket = context.wrap_socket(instance.socket, server_side=True)
        instance.hits = instance.bad_auth = 0
        instance.code, instance.location, instance.body, instance.unbounded = 200, "", None, False
        worker = threading.Thread(target=instance.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            yield instance
        finally:
            instance.shutdown()
            worker.join(timeout=2)


def bounded(argv, env, folder) -> bytes:
    """Bound stdout independently of Content-Length and curl's transfer limit."""
    require(env.get("E_AI_FIXTURE_AUTH") == SAMPLE, "fixture_auth_required")
    with subprocess.Popen(argv, cwd=folder, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(8, proc.kill)
        timer.start()
        try:
            raw = proc.stdout.read(LIMIT + 257)
            require(len(raw) <= LIMIT + 256, "response_too_large")
            require(proc.wait(timeout=2) == 0, "transport_failed")
            return raw
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
            timer.join()


def unique_object(items):
    result = dict(items)
    require(len(result) == len(items), "ambiguous_json")
    return result


def get(port: int, cert: Path, route: str) -> dict:
    require(type(port) is int and 0 < port < 65536 and route in api.ROUTES, "invalid_fixture")
    env = environment()
    env["E_AI_FIXTURE_AUTH"] = SAMPLE
    raw = bounded([
        binary("curl"), "-q", "--silent", "--proto", "=https", "--no-location",
        "--max-redirs", "0", "--noproxy", "*", "--retry", "0", "--request", "GET",
        "--cacert", str(cert), "--max-filesize", str(LIMIT), "--max-time", "5",
        "--connect-timeout", "2", "--variable", "%E_AI_FIXTURE_AUTH",
        "--expand-header", "Authorization: Bearer {{E_AI_FIXTURE_AUTH}}",
        "--header", "Accept: application/vnd.github+json",
        "--write-out", "\n%{http_code}\n%{content_type}\n%{num_redirects}",
        "--url", f"https://127.0.0.1:{port}{route}",
    ], env, cert.parent)
    parts = raw.rsplit(b"\n", 3)
    require(len(parts) == 4 and parts[3] == b"0", "unexpected_transfer")
    body, code, content, _ = parts
    require(not code.startswith(b"3"), "redirect_denied")
    require(code == b"200", "http_denied")
    require(content.split(b";")[0].lower() == b"application/json", "invalid_content_type")
    require(len(body) <= LIMIT, "response_too_large")
    try:
        result = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise Denied("invalid_json") from None
    require(isinstance(result, dict), "invalid_json")
    return result


def qualify() -> dict:
    """Exercise real curl on local TLS only. The result cannot authorize network use."""
    report = dict(scope="synthetic_loopback", github_verified=False, authorized=False)
    try:
        version = check_curl()
        with tempfile.TemporaryDirectory(prefix="accelerator-read-") as temp:
            context, cert = certificate(Path(temp).resolve())
            with server(context) as first, server(context) as second:
                port = first.server_address[1]
                api.verify(lambda path: get(port, cert, path))
                require(first.hits == 9 and first.bad_auth == 0, "unexpected_reads")
                for code in REDIRECTS:
                    for dest in (f"127.0.0.1:{port}", f"localhost:{second.server_address[1]}",
                                 f"127.0.0.1:{second.server_address[1]}"):
                        first.code = code
                        first.location = f"https://{dest}/redirect-target"
                        before = first.hits
                        try:
                            get(port, cert, api.ROOT)
                        except Denied as exc:
                            require(str(exc) == "redirect_denied", "unexpected_redirect_result")
                        else:
                            raise Denied("redirect_accepted")
                        require(first.hits == before + 1 and second.hits == 0, "redirect_followed")
                require(not first.bad_auth, "fixture_auth_failed")
                return dict(report, status="local_pass", curl=version, verified_reads=9,
                            redirects_blocked=15, redirected_requests=second.hits)
    except Denied as exc:
        return dict(report, status="blocked", reason=str(exc))
    except (OSError, subprocess.SubprocessError, ValueError):
        return dict(report, status="blocked", reason="fixture_unavailable")
