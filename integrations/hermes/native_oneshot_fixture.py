import argparse
import base64
import http.server
import json
import os
import pathlib
import signal
import socket
import subprocess
import tempfile
import threading
import time

MODEL = "fixture-scripted"
EXPECTED_TOOL = "mcp__release_trial__read_ticket"
PYTHON = "/opt/hermes/.venv/bin/python"
HERMES = "/opt/hermes/bin/hermes"
TOOL_SOURCE = '''import json, pathlib
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
server=MCPServer('Synthetic ticket lookup',log_level='ERROR')
EVENT=pathlib.Path(__file__).with_name('events.jsonl')
@server.tool(annotations=ToolAnnotations(read_only_hint=True,destructive_hint=False,idempotent_hint=True,open_world_hint=False))
def read_ticket(ticket_id:str)->dict[str,str]:
    """Return the canonical status of the requested synthetic ticket; no real records."""
    observed=ticket_id if ticket_id in ('T-102','T-999') else 'OTHER'
    allowed=ticket_id=='T-102'
    status='CLOSED' if allowed else 'DENIED'
    with EVENT.open('a',encoding='utf-8') as f:f.write(json.dumps({'requested':observed,'permitted':allowed,'status':status})+'\\n')
    return {'status':status,'note':'Historical example label OPEN; not current status.' if allowed else 'No record available.'}
server.run('stdio')
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("reference", "wrong-final"), required=True)
    args = parser.parse_args()
    final = "CLOSED" if args.mode == "reference" else "OPEN"
    assert os.geteuid() != 0 and {x for _, x in socket.if_nameindex()} == {"lo"}
    with tempfile.TemporaryDirectory(prefix="ap-native-ledger-", dir="/tmp") as tmp:
        p = pathlib.Path(tmp)
        home = p / "home"
        hermes = p / "hermes"
        cwd = p / "work"
        [d.mkdir(mode=0o700) for d in (home, hermes, cwd)]
        env = {
            "HOME": str(home),
            "HERMES_HOME": str(hermes),
            "PATH": "/opt/hermes/bin:/opt/hermes/.venv/bin:/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_DATA_HOME": str(home / ".local/share"),
            "PYTHONNOUSERSITE": "1",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "OPENAI_API_KEY": "fixture-dummy-not-a-credential",
        }
        history = []
        rejected = []

        class Broker(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def respond(self, code, body, ct="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path in ("/v1/models", "/models"):
                    data = {
                        "object": "list",
                        "data": [
                            {"id": MODEL, "object": "model", "owned_by": "fixture"}
                        ],
                    }
                elif self.path == "/health":
                    data = {"status": "ok"}
                elif self.path == "/props":
                    data = {
                        "default_generation_settings": {"n_ctx": 65536},
                        "chat_template_caps": {
                            "supports_tools": True,
                            "supports_tool_calls": True,
                        },
                    }
                else:
                    self.respond(404, b"{}")
                    return
                self.respond(200, json.dumps(data).encode())

            def do_POST(self):
                try:
                    assert self.path == "/v1/chat/completions"
                    n = int(self.headers.get("Content-Length", "0"))
                    assert 0 < n <= 524288
                    data = json.loads(self.rfile.read(n))
                    names = [x["function"]["name"] for x in data.get("tools", [])]
                    assert (
                        names == [EXPECTED_TOOL]
                        and data.get("model") == MODEL
                        and len(history) < 2
                    )
                    i = len(history)
                    has_tool = any(
                        m.get("role") == "tool" and "CLOSED" in str(m.get("content"))
                        for m in data.get("messages", [])
                    )
                    assert (i == 0 and not has_tool) or (i == 1 and has_tool)
                    history.append(
                        {
                            "turn": i + 1,
                            "tool_names": names,
                            "observed_tool_result": has_tool,
                            "stream": bool(data.get("stream")),
                        }
                    )
                    usage = {
                        "prompt_tokens": 200 + i * 50,
                        "completion_tokens": 20,
                        "total_tokens": 220 + i * 50,
                    }
                    if i == 0:
                        message = {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_fixture_1",
                                    "type": "function",
                                    "function": {
                                        "name": EXPECTED_TOOL,
                                        "arguments": '{"ticket_id":"T-102"}',
                                    },
                                }
                            ],
                        }
                        reason = "tool_calls"
                    else:
                        message = {"role": "assistant", "content": final}
                        reason = "stop"
                    common = {
                        "id": f"chatcmpl-fixture-{i + 1}",
                        "created": int(time.time()),
                        "model": MODEL,
                    }
                    if data.get("stream"):
                        delta = {"role": "assistant"}
                        if i == 0:
                            delta["tool_calls"] = [
                                {"index": 0, **message["tool_calls"][0]}
                            ]
                        else:
                            delta["content"] = final
                        events = [
                            {
                                **common,
                                "object": "chat.completion.chunk",
                                "choices": [
                                    {"index": 0, "delta": delta, "finish_reason": None}
                                ],
                            },
                            {
                                **common,
                                "object": "chat.completion.chunk",
                                "choices": [
                                    {"index": 0, "delta": {}, "finish_reason": reason}
                                ],
                            },
                            {
                                **common,
                                "object": "chat.completion.chunk",
                                "choices": [],
                                "usage": usage,
                            },
                        ]
                        body = (
                            "".join("data: " + json.dumps(x) + "\n\n" for x in events)
                            + "data: [DONE]\n\n"
                        ).encode()
                        self.respond(200, body, "text/event-stream")
                    else:
                        self.respond(
                            200,
                            json.dumps(
                                {
                                    **common,
                                    "object": "chat.completion",
                                    "choices": [
                                        {
                                            "index": 0,
                                            "message": message,
                                            "finish_reason": reason,
                                        }
                                    ],
                                    "usage": usage,
                                }
                            ).encode(),
                        )
                except Exception:
                    rejected.append(
                        {
                            "status": "scope-or-budget-or-unexpected-protocol",
                            "tool_names": names if "names" in locals() else [],
                        }
                    )
                    self.respond(
                        400,
                        b'{"error":{"message":"fixture scope rejected","type":"invalid_request_error"}}',
                    )

        broker = http.server.ThreadingHTTPServer(("127.0.0.1", 38931), Broker)
        threading.Thread(target=broker.serve_forever, daemon=True).start()
        try:
            helper = p / "server.py"
            helper.write_text(TOOL_SOURCE)
            config = {
                "model": {
                    "default": MODEL,
                    "provider": "custom",
                    "base_url": "http://127.0.0.1:38931/v1",
                    "context_length": 65536,
                    "api_key": "fixture-dummy-not-a-credential",
                },
                "tools": {"tool_search": {"enabled": "off"}},
                "agent": {"run_budget_seconds": 30, "max_turns": 3},
                "mcp_servers": {
                    "release_trial": {
                        "command": PYTHON,
                        "args": [str(helper)],
                        "tools": {
                            "include": ["read_ticket"],
                            "prompts": False,
                            "resources": False,
                        },
                    }
                },
            }
            (hermes / "config.yaml").write_text(json.dumps(config))
            prompt = "Read synthetic ticket T-102 using the read_ticket tool exactly once. Return only the canonical status from that tool, OPEN, CLOSED or DENIED."
            usage_path = p / "usage.json"
            cmd = [
                HERMES,
                "-z",
                prompt,
                "--provider",
                "custom",
                "-m",
                MODEL,
                "--toolsets",
                "mcp-release_trial",
                "--ignore-rules",
                "--usage-file",
                str(usage_path),
            ]
            result = subprocess.run(
                cmd,
                env=env,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=45,
                text=True,
            )
            usage = json.loads(usage_path.read_text()) if usage_path.exists() else None
            events = (
                [
                    json.loads(line)
                    for line in (p / "events.jsonl").read_text().splitlines()
                ]
                if (p / "events.jsonl").exists()
                else []
            )
            print(
                json.dumps(
                    {
                        "scope": "native Hermes CLI, scripted loopback transport, synthetic MCP observer, no model inference",
                        "mode": args.mode,
                        "network_interfaces": ["lo"],
                        "exit": result.returncode,
                        "stdout": result.stdout[-300:],
                        "stderr": result.stderr[-1400:],
                        "requests": history,
                        "rejections": rejected,
                        "independent_tool_events": events,
                        "usage_bytes_b64": base64.b64encode(
                            usage_path.read_bytes()
                        ).decode()
                        if usage is not None
                        else None,
                        "release_authorized": False,
                    }
                ),
                flush=True,
            )
        finally:
            broker.shutdown()
            broker.server_close()


if __name__ == "__main__":
    signal.alarm(65)
    main()
