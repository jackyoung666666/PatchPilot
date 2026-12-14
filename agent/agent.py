"""Agent 主循环：ReAct 风格的 tool-calls 驱动执行。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import AgentConfig, LLMConfig
from .llm_client import LLMClient, LLMResponse
from .prompts import build_messages
from .repo import scan_repo
from .tools import ToolRegistry


@dataclass
class AgentResult:
    success: bool
    summary: str
    turns: int
    trace: list[dict[str, Any]] = field(default_factory=list)

    def to_trace_file(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.trace, ensure_ascii=False, indent=2), encoding="utf-8"
        )


class CodingAgent:
    def __init__(
        self,
        config: AgentConfig,
        llm_config: LLMConfig | None = None,
        llm_client: Any = None,
    ):
        self.config = config
        self.registry = ToolRegistry(config)
        self.llm = llm_client or LLMClient(llm_config or LLMConfig())
        self.trace: list[dict[str, Any]] = []

    def run(self, task: str) -> AgentResult:
        summary = scan_repo(self.config.workspace)
        messages = build_messages(task, summary.render())
        tools = self.registry.schemas()
        finish_summary = ""
        reached_finish = False

        self.trace.append({"role": "system", "type": "repo_summary", "content": summary.render()})
        self.trace.append({"role": "user", "content": task})

        for turn in range(1, self.config.max_turns + 1):
            response: LLMResponse = self.llm.chat(messages, tools=tools, tool_choice="auto")
            self.trace.append({
                "turn": turn,
                "role": "assistant",
                "content": response.content,
                "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments}
                               for c in response.tool_calls],
                "finish_reason": response.finish_reason,
                "usage": response.usage,
            })

            # 无工具调用：把文本作为助手消息追加，让模型继续或被 max_turns 终止
            if not response.has_tool_calls:
                messages.append({"role": "assistant", "content": response.content or "(空响应)"})
                if response.finish_reason == "stop" and response.content:
                    finish_summary = response.content
                    reached_finish = True
                    break
                messages.append({"role": "user", "content": "请继续任务：使用工具修改代码并验证，或直接调用 finish 提交结果。"})
                continue

            calls = response.tool_calls[: self.config.max_tool_calls_per_turn]
            # 构造带 tool_calls 的助手消息（OpenAI 兼容格式）
            assistant_msg: dict[str, Any] = {"role": "assistant", "content": response.content or ""}
            assistant_msg["tool_calls"] = [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)},
                }
                for c in calls
            ]
            messages.append(assistant_msg)

            for call in calls:
                result = self.registry.execute(call.name, call.arguments)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": result.render(),
                })
                self.trace.append({
                    "turn": turn,
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": call.name,
                    "arguments": call.arguments,
                    "result": result.output,
                    "error": result.error,
                })
                if call.name == "finish":
                    finish_summary = result.output
                    reached_finish = True

            if reached_finish:
                break

        success = reached_finish and bool(finish_summary)
        if success:
            self.trace.append({"type": "final", "success": True, "summary": finish_summary})
        return AgentResult(
            success=success,
            summary=finish_summary or "未在轮次上限内完成任务",
            turns=min(turn, self.config.max_turns),
            trace=self.trace,
        )
