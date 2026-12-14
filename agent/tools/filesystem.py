"""文件系统工具：列目录、读文件、搜索、写入文件。所有路径限制在工作区内。"""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

from ..config import AgentConfig
from .base import Tool, ToolResult

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".mypy_cache", ".pytest_cache"}


class ToolWithWorkspace(Tool):
    def __init__(self, config: AgentConfig):
        self.config = config

    def _resolve(self, rel: str) -> Path:
        """把相对路径限制在工作区内，阻止越界访问。"""
        candidate = (self.config.workspace / rel).resolve()
        if candidate != self.config.workspace and self.config.workspace not in candidate.parents:
            raise ValueError(f"路径越出工作区: {rel}")
        return candidate


class ListDirTool(ToolWithWorkspace):
    name = "list_dir"
    description = "列出目录内容，用于理解仓库结构。传入相对路径，空字符串表示根目录。"
    parameters = {
        "properties": {
            "path": {"type": "string", "description": "相对工作区的目录路径"},
            "max_depth": {"type": "integer", "description": "最大展示深度，默认 2"},
        },
        "required": [],
    }

    def run(self, path: str = "", max_depth: int = 2, **_) -> ToolResult:
        try:
            root = self._resolve(path)
            if not root.exists():
                return ToolResult("", f"目录不存在: {path}")
            if not root.is_dir():
                return ToolResult("", f"不是目录: {path}")
            lines = []
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
                depth = Path(dirpath).relative_to(root).parts
                if len(depth) >= max_depth:
                    dirnames[:] = []
                prefix = "  " * len(depth)
                rel = Path(dirpath).relative_to(root).as_posix() or "."
                lines.append(f"{prefix}{rel}/")
                for f in sorted(filenames)[:60]:
                    lines.append(f"{prefix}  {f}")
            return ToolResult("\n".join(lines[:400]))
        except (ValueError, OSError) as exc:
            return ToolResult("", str(exc))


class ReadFileTool(ToolWithWorkspace):
    name = "read_file"
    description = "读取文本文件内容。大文件按行截断，可指定行范围。"
    parameters = {
        "properties": {
            "path": {"type": "string", "description": "相对工作区的文件路径"},
            "start_line": {"type": "integer", "description": "起始行号（含），从 1 开始"},
            "end_line": {"type": "integer", "description": "结束行号（含）"},
        },
        "required": ["path"],
    }

    def run(self, path: str, start_line: int = 1, end_line: int | None = None, **_) -> ToolResult:
        try:
            target = self._resolve(path)
            if not target.is_file():
                return ToolResult("", f"文件不存在: {path}")
            raw = target.read_bytes()
            if len(raw) > self.config.max_file_read_bytes:
                raw = raw[: self.config.max_file_read_bytes]
                truncated = "\n\n[文件过大，内容已截断]"
            else:
                truncated = ""
            text = raw.decode("utf-8", errors="replace")
            lines = text.splitlines()
            selected = lines[start_line - 1 : end_line]
            numbered = "\n".join(f"{start_line + i:>5} | {line}" for i, line in enumerate(selected))
            return ToolResult(f"文件: {path}（共 {len(lines)} 行）\n{numbered}{truncated}")
        except (ValueError, OSError) as exc:
            return ToolResult("", str(exc))


class GrepTool(ToolWithWorkspace):
    name = "grep"
    description = "在仓库中按关键词搜索代码行，用于定位相关模块。"
    parameters = {
        "properties": {
            "pattern": {"type": "string", "description": "要搜索的文本（非正则）"},
            "path": {"type": "string", "description": "搜索范围，默认整个工作区"},
            "file_glob": {"type": "string", "description": "文件名过滤，如 *.py"},
        },
        "required": ["pattern"],
    }

    def run(self, pattern: str, path: str = "", file_glob: str = "", **_) -> ToolResult:
        try:
            root = self._resolve(path)
            hits: list[str] = []
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
                for name in filenames:
                    if file_glob and not fnmatch.fnmatch(name, file_glob):
                        continue
                    fp = Path(dirpath) / name
                    try:
                        text = fp.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    for i, line in enumerate(text.splitlines(), 1):
                        if pattern in line:
                            rel = fp.relative_to(self.config.workspace).as_posix()
                            hits.append(f"{rel}:{i}: {line.strip()[:200]}")
                            if len(hits) >= 150:
                                return ToolResult("\n".join(hits) + "\n[结果过多已截断]")
            return ToolResult("\n".join(hits) if hits else "未找到匹配")
        except (ValueError, OSError) as exc:
            return ToolResult("", str(exc))


class WriteFileTool(ToolWithWorkspace):
    name = "write_file"
    description = "向工作区写入文件（覆盖）。用于新增代码文件或整体重写小文件。"
    parameters = {
        "properties": {
            "path": {"type": "string", "description": "相对工作区的文件路径"},
            "content": {"type": "string", "description": "文件完整内容"},
        },
        "required": ["path", "content"],
    }

    def run(self, path: str, content: str, **_) -> ToolResult:
        if not self.config.apply_patch:
            return ToolResult("", " dry-run 模式：已跳过实际写入")
        try:
            target = self._resolve(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return ToolResult(f"已写入文件: {path}（{len(content)} 字符）")
        except (ValueError, OSError) as exc:
            return ToolResult("", str(exc))
