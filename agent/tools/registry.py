"""工具注册表：集中装配并暴露给模型。"""

from __future__ import annotations

from ..config import AgentConfig
from .base import Tool, ToolResult
from .filesystem import GrepTool, ListDirTool, ReadFileTool, WriteFileTool
from .patch import ApplyPatchTool, DiffTool
from .shell import RunCommandTool


class FinishTool(Tool):
    """Agent 完成任务时调用，携带总结。"""

    name = "finish"
    description = "当任务已完成（功能实现且测试通过）时调用，提交最终结果总结。未完成不要调用。"
    parameters = {
        "properties": {
            "summary": {"type": "string", "description": "完成情况、修改点、测试结果总结"},
        },
        "required": ["summary"],
    }

    def run(self, **kwargs) -> ToolResult:
        return ToolResult(kwargs.get("summary", "已完成"))


class ToolRegistry:
    def __init__(self, config: AgentConfig):
        self.config = config
        self.tools: dict[str, Tool] = {}
        self._register(
            ListDirTool(config),
            ReadFileTool(config),
            GrepTool(config),
            WriteFileTool(config),
            ApplyPatchTool(config),
            DiffTool(config),
            RunCommandTool(config),
            FinishTool(),
        )

    def _register(self, *tools: Tool) -> None:
        for tool in tools:
            self.tools[tool.name] = tool

    def schemas(self) -> list[dict]:
        return [tool.schema() for tool in self.tools.values()]

    def execute(self, name: str, arguments: dict) -> ToolResult:
        tool = self.tools.get(name)
        if tool is None:
            return ToolResult("", f"未知工具: {name}")
        try:
            return tool.run(**arguments)
        except TypeError as exc:
            return ToolResult("", f"工具参数错误: {exc}")
        except Exception as exc:  # 工具异常统一转成结果，保证循环不中断
            return ToolResult("", f"工具执行异常: {type(exc).__name__}: {exc}")
