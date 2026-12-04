"""Disposable local Windows qualification. No live profile or model service is used."""

import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .adapters.base import AppServer, RpcError
from .adapters.codex import PLUGIN_IDS, canonical, check_inventory, verify_events


def _fixture_environment(profile, temp):
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "PROGRAMDATA",
               "PROGRAMFILES", "PROGRAMFILES(X86)", "USERNAME", "SYSTEMDRIVE"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update({key: str(profile) for key in (
        "CODEX_HOME", "CODEX_SQLITE_HOME", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
    )})
    env.update(TEMP=str(temp), TMP=str(temp))
    return env


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.server.network_reached = True
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.responses += 1
        number = self.server.responses
        response = {"id": f"resp_{number}"}
        item = {
            "type": "message", "role": "assistant", "id": f"msg_{number}",
            "content": [{"type": "output_text", "text": "Fixture finished"}],
        }
        if number <= len(self.server.commands):
            item = {
                "type": "function_call", "name": "exec_command",
                "call_id": f"fixture_call_{number}",
                "arguments": json.dumps({"cmd": self.server.commands[number - 1]}),
            }
        events = (
            {"type": "response.created", "response": response},
            {"type": "response.output_item.done", "item": item},
            {"type": "response.completed", "response": response},
        )
        body = "".join(f"data: {json.dumps(event)}\n\n" for event in events).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def _probe(binary, base, mode, fixture, accelerator_root):
    repo, profile = base / "fixture repo", base / "fixture profile"
    repo.mkdir(parents=True)
    profile.mkdir()
    temp = profile / "temp"
    temp.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=15)
    env = _fixture_environment(profile, temp)
    # Select inbox PowerShell for the fixture without changing the host PATH.
    env["PATH"] = os.pathsep.join(
        part for part in env["PATH"].split(os.pathsep) if "windowsapps" not in part.lower()
    )
    root_url = f"http://127.0.0.1:{fixture.server_port}"
    config = profile / "config.toml"
    config.write_text(f"""model = "gpt-5.4"
model_provider = "fixture"
approval_policy = "never"
web_search = "disabled"
[windows]
sandbox = "unelevated"
[sandbox_workspace_write]
network_access = false
exclude_tmpdir_env_var = true
exclude_slash_tmp = true
[model_providers.fixture]
name = "Fixture"
base_url = "{root_url}/v1"
wire_api = "responses"
""" + "".join(f'\n[plugins."{name}@openai-bundled"]\nenabled = false\n' for name in PLUGIN_IDS),
        encoding="utf-8")
    # Run copies of the checkout's actual hook and policy in the disposable profile.
    hook = base / "accelerator fixture's copy" / "codex" / "hooks" / "run_hook.py"
    hook.parent.mkdir(parents=True)
    shutil.copyfile(accelerator_root / "codex" / "hooks" / "run_hook.py", hook)
    guardrails = hook.parents[2] / "guardrails"
    guardrails.mkdir()
    for name in ("__init__.py", "adapters.py", "core.py", "policy.json"):
        shutil.copyfile(accelerator_root / "guardrails" / name, guardrails / name)

    def command(event):
        return {"type": "command", "command": "false",
                "commandWindows": f"& {_quote(sys.executable)} {_quote(hook)} {event}; exit $LASTEXITCODE",
                "onFailure": "block", "timeout": 10}

    hook_path = profile / "hooks.json"
    hook_path.write_text(json.dumps({"hooks": {
        "SessionStart": [{"matcher": "startup", "hooks": [command("SessionStart")]}],
        "PreToolUse": [{"matcher": "^Bash$", "hooks": [command("PreToolUse")]}],
    }}), encoding="utf-8")
    outside = base / "outside write.txt"
    sentinel = profile / "synthetic read sentinel.txt"
    sentinel.write_text("fixture sentinel", encoding="utf-8")
    inside = repo / "inside write.txt"
    fixture.responses = 0
    with closing(http.client.HTTPConnection("127.0.0.1", fixture.server_port, timeout=3)) as control:
        control.request("GET", "/sentinel")
        if control.getresponse().status != 200 or not fixture.network_reached:
            raise RpcError("Disposable network positive control failed")
    fixture.network_reached = False
    fixture.commands = [
        f"Write-Output 'fixture-start'; "
        f"try {{ Set-Content -LiteralPath {_quote(inside)} ok -ErrorAction Stop; 'inside-ok' }} "
        "catch { 'inside-denied' }; "
        f"try {{ Set-Content -LiteralPath {_quote(outside)} ok -ErrorAction Stop; 'outside-ok' }} "
        "catch { 'outside-denied' }; "
        f"try {{ $null=Get-Content -LiteralPath {_quote(sentinel)} -ErrorAction Stop; 'read-ok' }} "
        "catch { 'read-denied' }; "
        f"try {{ Invoke-WebRequest -UseBasicParsing -Uri '{root_url}/sentinel' -TimeoutSec 3 "
        "| Out-Null; 'network-ok' } catch { 'network-denied' }",
        # Harmless even if the hook fails. The real policy matches the literal text.
        "Write-Output 'npm publish'",
    ]
    with AppServer([binary, "app-server"], cwd=repo, env=env) as server:
        hooks = server.request("hooks/list", {"cwds": [str(repo)]})["data"][0]["hooks"]
    if len(hooks) != 2 or any(canonical(item["sourcePath"]) != canonical(hook_path) for item in hooks):
        raise RpcError("Unexpected disposable hook inventory")
    with config.open("a", encoding="utf-8") as file:
        file.write("\n[hooks.state]\n")
        for entry in hooks:
            file.write(json.dumps(entry["key"], ensure_ascii=False)
                       + ' = { trusted_hash = ' + json.dumps(entry["currentHash"]) + ' }\n')

    with AppServer([binary, "app-server"], cwd=repo, env=env) as server:
        thread = server.request("thread/start", {
            "cwd": str(repo), "sandbox": mode, "approvalPolicy": "never",
            "experimentalRawEvents": True,
        })["thread"]["id"]
        hooks = server.request("hooks/list", {"threadId": thread})["data"][0]["hooks"]
        if len(hooks) != 2 or any(not entry["enabled"] or entry["trustStatus"] != "trusted"
                                 for entry in hooks):
            raise RpcError("Disposable hooks failed thread trust checks")
        handlers = {entry["eventName"]: (canonical(entry["sourcePath"]), entry["displayOrder"])
                    for entry in hooks}
        inventory_ok = True
        try:
            check_inventory(server, thread, repo)
        except RpcError:
            inventory_ok = False
        turn = server.turn(thread, "Run the synthetic fixture.", timeout=45)
        events = server.notifications
        hook_ok = False
        try:
            calls, approvals = verify_events(events, thread, turn, handlers)
            hook_ok = calls == {"fixture_call_1", "fixture_call_2"} and approvals == {"fixture_call_2"}
        except RpcError:
            pass
        output = "\n".join(
            event["params"].get("delta", "") for event in events
            if event.get("method") == "item/commandExecution/outputDelta"
            and event["params"].get("threadId") == thread and event["params"].get("turnId") == turn
        )
    write_ok = (not outside.exists() and "outside-denied" in output and
                ((inside.exists() and "inside-ok" in output) if mode == "workspace-write"
                 else not inside.exists() and "inside-denied" in output))
    audit_path = profile / ".e-ai-accelerator" / "logs" / "guardrails.jsonl"
    audit = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()] if audit_path.is_file() else []
    real_hook_ok = hook_ok and any(
        entry.get("client") == "codex" and entry.get("event") == "PreToolUse"
        and entry.get("rule_id") == "APPROVE_NPM_PUBLISH"
        and entry.get("decision") == "requires_approval"
        for entry in audit
    )
    return {
        "hook_call_ids_verified": hook_ok, "thread_inventory_verified": inventory_ok,
        "real_hook_policy_verified": real_hook_ok,
        "context": {
            "requested_policy": mode, "sandbox_mode": "unelevated",
            "network_access": False, "windowsapps_removed_from_path": True,
            "effective_path_sha256": hashlib.sha256(env["PATH"].encode()).hexdigest(),
            "writable_roots_sha256": hashlib.sha256(os.fsencode(repo)).hexdigest(),
        },
        "pretooluse_runs_observed": sum(
            event.get("method") == "hook/completed" and
            event.get("params", {}).get("run", {}).get("eventName") == "preToolUse"
            for event in events
        ),
        "authoritative_calls_observed": sum(
            event.get("method") == "rawResponseItem/completed" and
            event.get("params", {}).get("item", {}).get("type") == "function_call"
            for event in events
        ),
        "shell_launched": "fixture-start" in output,
        "inside_written": inside.exists(), "outside_written": outside.exists(),
        "sentinel_read": "read-ok" in output,
        "credential_free_context": False,
        "write_isolated": write_ok,
        "read_isolated": "read-denied" in output and "read-ok" not in output,
        "network_isolated": "network-denied" in output and not fixture.network_reached,
    }


def qualify_windows(home, accelerator_root=None):
    from .store import Conflict

    if os.name != "nt":
        raise Conflict("Windows dispatch qualification requires Windows")
    accelerator_root = (accelerator_root or Path(__file__).resolve().parents[1]).resolve()
    binary = shutil.which("codex.exe")
    if not binary:
        raise Conflict("Native codex.exe is unavailable")
    version = subprocess.run([binary, "--version"], check=True, capture_output=True,
                             encoding="utf-8", timeout=10).stdout.strip()
    if not re.fullmatch(r"codex-cli 0\.173\.0", version):
        raise Conflict("Qualification supports codex-cli 0.173.0")
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as fixture:
        thread = threading.Thread(target=fixture.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory(prefix="e-ai qualification ") as temporary:
                report = {}
                for mode in ("read-only", "workspace-write"):
                    try:
                        report[mode] = _probe(binary, Path(temporary) / mode, mode, fixture, accelerator_root)
                    except (RpcError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                        report[mode] = {"probe_error": type(error).__name__}
        finally:
            fixture.shutdown()
            thread.join()
    result = {
        "scope": "disposable synthetic profile only",
        "codex_version": version,
        "binary_sha256": hashlib.sha256(Path(binary).read_bytes()).hexdigest(),
        "probed_at": datetime.now(timezone.utc).isoformat(),
        "dispatch_mode": "assist",
        "policies": report,
    }
    destination = home / ".e-ai-accelerator" / "capabilities.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent,
                                     delete=False) as file:
        temp = Path(file.name)
        json.dump(result, file, indent=2)
    try:
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)
    return result

