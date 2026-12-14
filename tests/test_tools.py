"""工具层单元测试。"""

from __future__ import annotations

from pathlib import Path

from agent.config import AgentConfig
from agent.tools.patch import ApplyPatchTool
from agent.tools.registry import ToolRegistry
from agent.tools.shell import RunCommandTool


def test_registry_exposes_all_tools():
    registry = ToolRegistry(AgentConfig())
    names = set(registry.tools)
    assert {"list_dir", "read_file", "grep", "write_file", "apply_patch",
            "git_diff", "run_command", "finish"} <= names
    schemas = registry.schemas()
    assert all(s["type"] == "function" for s in schemas)


def test_read_and_grep(buggy_repo: Path):
    registry = ToolRegistry(AgentConfig(workspace=buggy_repo))
    read = registry.execute("read_file", {"path": "pricing.py"})
    assert read.ok and "discounted_price" in read.output
    grep = registry.execute("grep", {"pattern": "return price", "file_glob": "*.py"})
    assert grep.ok and "pricing.py" in grep.output


def test_path_escape_blocked(buggy_repo: Path):
    registry = ToolRegistry(AgentConfig(workspace=buggy_repo))
    result = registry.execute("read_file", {"path": "../../etc/passwd"})
    assert not result.ok and "工作区" in result.error


def test_apply_patch_updates_file(buggy_repo: Path):
    patch = (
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
    tool = ApplyPatchTool(AgentConfig(workspace=buggy_repo))
    result = tool.run(patch=patch)
    assert result.ok, result.error
    content = (buggy_repo / "pricing.py").read_text(encoding="utf-8")
    assert "min(1.0, rate)" in content


def test_apply_patch_add_and_delete(buggy_repo: Path):
    tool = ApplyPatchTool(AgentConfig(workspace=buggy_repo))
    add = tool.run(patch="*** Begin Patch\n*** Add File: new.py\n+X = 1\n*** End Patch\n")
    assert add.ok and (buggy_repo / "new.py").read_text().strip() == "X = 1"
    delete = tool.run(patch="*** Begin Patch\n*** Delete File: new.py\n*** End Patch\n")
    assert delete.ok and not (buggy_repo / "new.py").exists()


def test_dry_run_does_not_modify(buggy_repo: Path):
    tool = ApplyPatchTool(AgentConfig(workspace=buggy_repo, apply_patch=False))
    patch = "*** Begin Patch\n*** Update File: pricing.py\n@@\n-    return price * (1 - rate)\n+    return 0.0\n*** End Patch\n"
    result = tool.run(patch=patch)
    assert result.ok
    assert "1 - rate" in (buggy_repo / "pricing.py").read_text()


def test_command_whitelist(buggy_repo: Path):
    tool = RunCommandTool(AgentConfig(workspace=buggy_repo))
    blocked = tool.run(command="rm -rf /")
    assert not blocked.ok
    allowed = tool.run(command="python -c \"print(2+2)\"")
    assert allowed.ok and "4" in allowed.output
