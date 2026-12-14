"""命令执行工具：运行测试/构建命令，带白名单与超时保护。"""

from __future__ import annotations

import os
import shlex
import subprocess

from ..config import AgentConfig
from .base import Tool, ToolResult


class RunCommandTool(Tool):
    name = "run_command"
    description = (
        "在工作区执行构建/测试命令，如 pytest -q、python -m unittest、git status。"
        "命令需在允许列表中，超时会被终止。"
    )
    parameters = {
        "properties": {
            "command": {"type": "string", "description": "要执行的命令"},
        },
        "required": ["command"],
    }

    def __init__(self, config: AgentConfig):
        self.config = config

    def run(self, command: str, **_) -> ToolResult:
        try:
            parts = shlex.split(command)
        except ValueError as exc:
            return ToolResult("", f"命令解析失败: {exc}")
        if not parts:
            return ToolResult("", "空命令")

        allowed = self.config.allowed_commands
        if allowed and parts[0] not in allowed:
            return ToolResult("", f"命令不在白名单: {parts[0]}。允许: {', '.join(allowed)}")

        dangerous = {"rm", "mv", "dd", "mkfs", "shutdown", "reboot", "curl", "wget"}
        if set(parts) & dangerous:
            return ToolResult("", "命令包含被禁止的危险操作")

        env = os.environ.copy()
        env.update(self.config.env)
        try:
            proc = subprocess.run(
                parts,
                cwd=self.config.workspace,
                capture_output=True,
                text=True,
                timeout=self.config.command_timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return ToolResult("", f"命令超时（{self.config.command_timeout}s）")
        except OSError as exc:
            return ToolResult("", str(exc))

        output = (proc.stdout or "") + (f"\n[stderr]\n{proc.stderr}" if proc.stderr else "")
        output = output[-12_000:]
        if proc.returncode != 0:
            return ToolResult(output, f"命令退出码 {proc.returncode}")
        return ToolResult(output or "（命令成功，无输出）")
