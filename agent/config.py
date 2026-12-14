"""配置管理：模型端点、工具权限、循环上限等。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class LLMConfig:
    """InfiniLM（OpenAI 兼容 Chat Completions）配置。"""

    base_url: str = field(
        default_factory=lambda: os.getenv("AGENT_LLM_BASE_URL", "http://127.0.0.1:8000/v1")
    )
    model: str = field(default_factory=lambda: os.getenv("AGENT_LLM_MODEL", "qwen3-coder"))
    api_key: str = field(default_factory=lambda: os.getenv("AGENT_LLM_API_KEY", "EMPTY"))
    temperature: float = 0.2
    max_tokens: int = 8192
    timeout: int = 120
    max_retries: int = 3
    # InfiniLM 通过 --tool-call-parser 指定解析器，这里仅记录，便于报告复现
    tool_call_parser: str = field(
        default_factory=lambda: os.getenv("AGENT_TOOL_PARSER", "qwen3_coder")
    )


@dataclass
class AgentConfig:
    """Agent 运行配置。"""

    workspace: Path = field(default_factory=lambda: Path.cwd().resolve())
    max_turns: int = 40
    max_tool_calls_per_turn: int = 8
    command_timeout: int = 120
    max_file_read_bytes: int = 200_000
    # 允许执行的命令白名单前缀；为空表示不限制（由 run_command 工具单独校验）
    allowed_commands: tuple[str, ...] = ("pytest", "python", "python3", "git", "ls", "cat", "grep")
    trace_path: Path | None = None
    # 是否允许 Agent 真正修改文件；false 时进入 dry-run（仅输出补丁）
    apply_patch: bool = True
    # 传给子进程命令的环境变量覆盖（如隔离有缺陷的 pytest 插件）
    env: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.workspace = Path(self.workspace).resolve()


def load_config(workspace: str | Path | None = None, **overrides) -> AgentConfig:
    """从环境变量与参数构造配置。"""
    cfg = AgentConfig()
    if workspace:
        cfg.workspace = Path(workspace).resolve()
    for key, value in overrides.items():
        if hasattr(cfg, key):
            setattr(cfg, key, value)
    return cfg
