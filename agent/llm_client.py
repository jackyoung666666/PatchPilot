"""InfiniLM Chat Completions 客户端（OpenAI 兼容协议 + tool_calls）。

InfiniLM 的推理服务暴露 OpenAI 兼容的 /v1/chat/completions 接口，
并以 --tool-call-parser 选择工具调用解析器。本模块只负责协议层：
发请求、收 tool_calls、把工具结果按 tool_call_id 回填，不执行工具本身。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import LLMConfig


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall]
    finish_reason: str = "stop"
    usage: dict[str, Any] | None = None

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


class LLMClient:
    """轻量 HTTP 客户端，不依赖 openai SDK，便于在评测环境直接运行。"""

    def __init__(self, config: LLMConfig):
        self.config = config
        self.chat_url = config.base_url.rstrip("/") + "/chat/completions"

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice

        last_error: Exception | None = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                raw = self._post(payload)
                return self._parse(raw)
            except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                last_error = exc
                if attempt < self.config.max_retries:
                    time.sleep(2 ** (attempt - 1))
        raise RuntimeError(f"LLM 请求失败（重试 {self.config.max_retries} 次）: {last_error}")

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.chat_url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @staticmethod
    def _parse(raw: dict[str, Any]) -> LLMResponse:
        try:
            choice = raw["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError) as exc:
            raise ValueError(f"响应结构异常: {raw}") from exc

        tool_calls: list[ToolCall] = []
        for call in message.get("tool_calls") or []:
            fn = call.get("function", {})
            args = fn.get("arguments", "{}")
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append(
                ToolCall(id=call.get("id", ""), name=fn.get("name", ""), arguments=args)
            )

        return LLMResponse(
            content=message.get("content") or "",
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason", "stop"),
            usage=raw.get("usage"),
        )


class MockLLMClient:
    """按预设脚本依次返回响应，用于单元测试与离线演示，无需真实模型服务。"""

    def __init__(self, script: list[dict[str, Any]]):
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
    ) -> LLMResponse:
        self.calls.append({"messages": messages, "tools": tools, "tool_choice": tool_choice})
        if not self.script:
            return LLMResponse(content="（mock 脚本已用尽）", tool_calls=[])
        step = self.script.pop(0)
        tool_calls = [
            ToolCall(id=t["id"], name=t["name"], arguments=t.get("arguments", {}))
            for t in step.get("tool_calls", [])
        ]
        return LLMResponse(
            content=step.get("content", ""),
            tool_calls=tool_calls,
            finish_reason="tool_calls" if tool_calls else "stop",
        )
