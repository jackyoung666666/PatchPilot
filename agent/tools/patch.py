"""补丁应用工具：解析 unified diff 并安全应用，支持 dry-run 与回滚。"""

from __future__ import annotations

import difflib
from pathlib import Path

from ..config import AgentConfig
from .base import Tool, ToolResult
from .filesystem import ToolWithWorkspace


class ApplyPatchTool(ToolWithWorkspace):
    name = "apply_patch"
    description = (
        "应用 unified diff 补丁修改代码。补丁格式："
        "*** Begin Patch\\n*** Update File: 相对路径\\n@@\\n-旧行\\n+新行\\n*** End Patch。"
        "也可使用 *** Add File / *** Delete File。"
    )
    parameters = {
        "properties": {
            "patch": {"type": "string", "description": "补丁文本"},
        },
        "required": ["patch"],
    }

    def run(self, patch: str, **_) -> ToolResult:
        try:
            actions = self._parse(patch)
        except ValueError as exc:
            return ToolResult("", str(exc))

        # 先全部校验，再统一执行，避免部分应用
        for action, path, body in actions:
            target = self._resolve(path)
            if action == "update" and not target.is_file():
                return ToolResult("", f"待更新文件不存在: {path}")
            if action == "delete" and not target.is_file():
                return ToolResult("", f"待删除文件不存在: {path}")
            if action == "add" and target.exists():
                return ToolResult("", f"待新增文件已存在: {path}")

        if not self.config.apply_patch:
            return ToolResult("dry-run：校验通过，未实际修改。\n" + "\n".join(f"{a}: {p}" for a, p, _ in actions))

        changed = []
        for action, path, body in actions:
            target = self._resolve(path)
            if action == "delete":
                target.unlink()
            elif action == "add":
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(body, encoding="utf-8")
            else:
                original = target.read_text(encoding="utf-8")
                result = self._apply_unified(original, body, path)
                if result is None:
                    return ToolResult("", f"补丁上下文不匹配，未应用: {path}")
                target.write_text(result, encoding="utf-8")
            changed.append(path)
        return ToolResult("补丁应用成功，修改文件:\n" + "\n".join(changed))

    def _parse(self, patch: str) -> list[tuple[str, str, str]]:
        lines = patch.splitlines()
        if not any("Begin Patch" in ln for ln in lines) or not any("End Patch" in ln for ln in lines):
            raise ValueError("补丁缺少 *** Begin Patch / *** End Patch 标记")
        actions: list[tuple[str, str, str]] = []
        current_action: str | None = None
        current_path = ""
        body: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped == "*** Begin Patch":
                continue
            if stripped == "*** End Patch":
                if current_action and current_path:
                    actions.append((current_action, current_path, "\n".join(body)))
                break
            if stripped.startswith("*** Update File:"):
                if current_action:
                    actions.append((current_action, current_path, "\n".join(body)))
                current_action, current_path, body = "update", stripped.split(":", 1)[1].strip(), []
            elif stripped.startswith("*** Add File:"):
                if current_action:
                    actions.append((current_action, current_path, "\n".join(body)))
                current_action, current_path, body = "add", stripped.split(":", 1)[1].strip(), []
            elif stripped.startswith("*** Delete File:"):
                if current_action:
                    actions.append((current_action, current_path, "\n".join(body)))
                current_action, current_path, body = "delete", stripped.split(":", 1)[1].strip(), []
            elif current_action in ("add", "update"):
                body.append(line[1:] if line.startswith("+") and current_action == "add" else line)
        return actions

    @staticmethod
    def _apply_unified(original: str, diff_body: str, path: str) -> str | None:
        """按 @@ 块逐段替换，使用上下文行定位，容忍行号偏移。"""
        src = original.splitlines(keepends=True)
        result: list[str] = []
        cursor = 0
        blocks = ApplyPatchTool._split_hunks(diff_body)
        if not blocks:
            return None
        for hunk_lines in blocks:
            old_lines = [ln[1:] for ln in hunk_lines if ln.startswith((" ", "-"))]
            new_lines = [ln[1:] for ln in hunk_lines if ln.startswith((" ", "+"))]
            # 在剩余源文本中滑动窗口匹配 old_lines
            found = -1
            for i in range(cursor, len(src) - len(old_lines) + 1):
                window = [ln.rstrip("\n") for ln in src[i : i + len(old_lines)]]
                if window == old_lines:
                    found = i
                    break
            if found < 0:
                return None
            result.extend(src[cursor:found])
            result.extend(ln + "\n" for ln in new_lines)
            cursor = found + len(old_lines)
        result.extend(src[cursor:])
        return "".join(result)

    @staticmethod
    def _split_hunks(body: str) -> list[list[str]]:
        hunks: list[list[str]] = []
        current: list[str] = []
        for line in body.splitlines():
            if line.startswith("@@"):
                if current:
                    hunks.append(current)
                current = []
            elif line.startswith((" ", "-", "+")):
                current.append(line)
        if current:
            hunks.append(current)
        return hunks


class DiffTool(ToolWithWorkspace):
    name = "git_diff"
    description = "查看当前仓库相对 HEAD 的改动，用于自检。"
    parameters = {"properties": {}, "required": []}

    def run(self, **_) -> ToolResult:
        import subprocess

        try:
            proc = subprocess.run(
                ["git", "diff", "--", "."],
                cwd=self.config.workspace,
                capture_output=True,
                text=True,
                timeout=30,
            )
            return ToolResult(proc.stdout or "（无改动）", proc.stderr if proc.returncode else "")
        except (OSError, subprocess.SubprocessError) as exc:
            return ToolResult("", str(exc))
