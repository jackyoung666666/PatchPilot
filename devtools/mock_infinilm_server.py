"""本地 InfiniLM 协议模拟服务：用真实 HTTP 验证 Agent 的协议对接链路。

为什么需要它
------------
单元测试里的 MockLLMClient 是直接注入 Python 对象的，跳过了 HTTP 层，
因此无法暴露以下真实联调才会出现的问题：
  * base_url / chat/completions 路径拼错
  * 请求头（Content-Type / Authorization）缺失或格式不对
  * tools / tool_choice 字段没发出去
  * 模型返回的 arguments 是 JSON 字符串而非 dict，解析分支是否真的走到
  * 多轮 tool_calls 的 tool_call_id 回填是否正确

本服务实现 OpenAI 兼容的 POST /v1/chat/completions，按「预置脚本」返回
tool_calls，行为与真实 InfiniLM（--tool-call-parser 解析后）一致：
arguments 以 JSON 字符串下发。它只用于联调，绝不替代真实模型评测。

独立运行（供手动 curl 验证）：
    python devtools/mock_infinilm_server.py --port 8000

在测试里启动：
    server, thread = start_mock_server()
    port = server.server_address[1]
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

PATCH = (
    "*** Begin Patch\n"
    "*** Update File: pricing.py\n"
    "@@\n"
    " def discounted_price(price: float, rate: float) -> float:\n"
    "     \"\"\"返回折后价，rate 为折扣比例(0~1)。\"\"\"\n"
    "-    return price * (1 - rate)\n"
    "+    rate = max(0.0, min(1.0, rate))\n"
    "+    return price * (1 - rate)\n"
    "*** End Patch\n"
)

# 与 tests/test_agent.py 相同的 5 步修复流程，但这次经过真实 HTTP。
DEFAULT_SCRIPT: list[dict[str, Any]] = [
    {
        "content": "先读取仓库和定价模块",
        "calls": [
            {"name": "list_dir", "arguments": {"path": "", "max_depth": 2}},
            {"name": "read_file", "arguments": {"path": "pricing.py"}},
        ],
    },
    {
        "content": "运行测试确认缺陷",
        "calls": [
            {"name": "run_command", "arguments": {"command": "python -m pytest -q"}},
        ],
    },
    {
        "content": "折扣比例未封顶导致负价，修复",
        "calls": [
            {"name": "apply_patch", "arguments": {"patch": PATCH}},
        ],
    },
    {
        "content": "验证修复",
        "calls": [
            {"name": "run_command", "arguments": {"command": "python -m pytest -q"}},
            {"name": "git_diff", "arguments": {}},
        ],
    },
    {
        "content": "测试通过，提交结果",
        "calls": [
            {
                "name": "finish",
                "arguments": {
                    "summary": "修复折扣比例未封顶问题，3 项测试全部通过（HTTP 联调）"
                },
            },
        ],
    },
]

# 进入第 i 步之前，对话中应累计出现的 tool 消息条数。
_EXPECTED_TOOL_MSGS = [0, 2, 3, 4, 6]


def _pick_step(messages: list[dict[str, Any]], n_steps: int) -> int:
    """按已回填的 tool 消息数决定当前响应步骤，模拟无状态模型的行为。"""
    n_tool = sum(1 for m in messages if m.get("role") == "tool")
    idx = 0
    for i, expected in enumerate(_EXPECTED_TOOL_MSGS[:n_steps]):
        if n_tool == expected:
            idx = i
            break
    else:
        idx = n_steps - 1
    return min(idx, n_steps - 1)


def make_response(
    payload: dict[str, Any], step: dict[str, Any], idx: int
) -> dict[str, Any]:
    """构造标准 OpenAI Chat Completions 响应，arguments 为 JSON 字符串。"""
    calls = []
    for j, call in enumerate(step["calls"]):
        calls.append(
            {
                "id": f"call_{idx}_{j}",
                "type": "function",
                "function": {
                    "name": call["name"],
                    # 关键：真实模型返回的是字符串，不是对象
                    "arguments": json.dumps(call["arguments"], ensure_ascii=False),
                },
            }
        )
    return {
        "id": f"chatcmpl-mock-{idx}-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": payload.get("model", "mock-infinilm"),
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": step.get("content", ""),
                    "tool_calls": calls,
                },
                "finish_reason": "tool_calls" if calls else "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 100 + idx * 50,
            "completion_tokens": 40,
            "total_tokens": 140 + idx * 50,
        },
    }


class _Handler(BaseHTTPRequestHandler):
    server_version = "MockInfiniLM/1.0"

    def do_POST(self) -> None:  # noqa: N802 - http.server 约定
        path = self.path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            self._send(400, {"error": {"message": f"bad request: {exc}"}})
            return

        # 记录完整请求，供联调测试断言协议细节
        self.server.requests.append(  # type: ignore[attr-defined]
            {
                "path": path,
                "headers": {
                    "Content-Type": self.headers.get("Content-Type"),
                    "Authorization": self.headers.get("Authorization"),
                },
                "payload": payload,
            }
        )

        if path != "/v1/chat/completions":
            self._send(404, {"error": {"message": f"no endpoint: {path}"}})
            return

        script = self.server.script  # type: ignore[attr-defined]
        idx = _pick_step(payload.get("messages", []), len(script))
        self._send(200, make_response(payload, script[idx], idx))

    def _send(self, status: int, obj: dict[str, Any]) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        pass  # 联调时静默，避免刷屏；需要调试可改为 print


def start_mock_server(
    script: list[dict[str, Any]] | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
) -> tuple[ThreadingHTTPServer, threading.Thread]:
    """启动模拟服务，返回 (server, thread)。port=0 表示自动选空闲端口。"""
    server = ThreadingHTTPServer((host, port), _Handler)
    server.script = script or DEFAULT_SCRIPT  # type: ignore[attr-defined]
    server.requests = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def stop_mock_server(server: ThreadingHTTPServer, thread: threading.Thread) -> None:
    server.shutdown()
    thread.join(timeout=5)
    server.server_close()


def _main() -> None:
    ap = argparse.ArgumentParser(description="本地 InfiniLM 协议模拟服务")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()

    server, thread = start_mock_server(port=args.port, host=args.host)
    print(f"Mock InfiniLM 已启动: http://{args.host}:{server.server_address[1]}/v1")
    print("脚本步骤数:", len(server.script))  # type: ignore[attr-defined]
    print("Ctrl-C 退出")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n共收到请求:", len(server.requests))  # type: ignore[attr-defined]
        stop_mock_server(server, thread)


if __name__ == "__main__":
    _main()
