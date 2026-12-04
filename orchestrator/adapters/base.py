"""Transport for a private, stdio-only app-server child."""

import json
import os
import queue
import subprocess
import threading
import time


class RpcError(RuntimeError):
    pass


class AppServer:
    def __init__(self, argv, *, cwd, env):
        self.argv, self.cwd, self.env = argv, cwd, env
        self.messages = queue.Queue()
        self.notifications = []
        self.serial = 0

    def __enter__(self):
        self.process = subprocess.Popen(
            self.argv, cwd=self.cwd, env=self.env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", shell=False,
        )
        for stream, dispatch in (
            (self.process.stdout, self.messages.put),
            (self.process.stderr, lambda _: None),
        ):
            threading.Thread(target=self._drain, args=(stream, dispatch), daemon=True).start()
        try:
            self.request("initialize", {
                "clientInfo": {"name": "e-ai-accelerator", "version": "1"},
                "capabilities": {"experimentalApi": True},
            })
            self.send({"method": "initialized"})
        except BaseException:
            self.__exit__()
            raise
        return self

    @staticmethod
    def _drain(stream, dispatch):
        try:
            for line in stream:
                dispatch(line)
        finally:
            dispatch(None)

    def __exit__(self, *_):
        if self.process.poll() is None:
            if os.name == "nt":
                try:
                    subprocess.run(
                        ["taskkill.exe", "/PID", str(self.process.pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
            if self.process.poll() is None:
                self.process.kill()
        self.process.wait(timeout=10)
        self.process.stdin.close()
        self.process.stdout.close()
        self.process.stderr.close()

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def receive(self, deadline):
        try:
            line = self.messages.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty as error:
            raise RpcError("app-server response deadline exceeded") from error
        if line is None:
            raise RpcError("app-server closed its response stream")
        message = json.loads(line)
        if "method" in message and "id" in message:
            self.send({"id": message["id"], "error": {
                "code": -32601, "message": "Interactive requests are disabled",
            }})
        return message

    def request(self, method, params, timeout=15):
        self.serial += 1
        request_id = self.serial
        self.send({"id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            message = self.receive(deadline)
            if message.get("id") == request_id and "method" not in message:
                if "error" in message:
                    raise RpcError(f"app-server rejected {method} ({message['error'].get('code')})")
                return message["result"]
            if "method" in message and "id" not in message:
                self.notifications.append(message)

    def turn(self, thread_id, prompt, timeout=30):
        turn = self.request("turn/start", {
            "threadId": thread_id, "input": [{"type": "text", "text": prompt}],
        })["turn"]
        turn_id = turn["id"]
        deadline = time.monotonic() + timeout
        while not any(
            event.get("method") == "turn/completed"
            and event["params"].get("threadId") == thread_id
            and event["params"]["turn"]["id"] == turn_id
            for event in self.notifications
        ):
            message = self.receive(deadline)
            if "method" in message and "id" not in message:
                self.notifications.append(message)
        return turn_id

