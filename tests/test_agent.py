"""Agent 端到端闭环测试：用 Mock LLM 驱动完整修复流程。"""

from __future__ import annotations

from pathlib import Path

from agent.agent import CodingAgent
from agent.config import AgentConfig
from agent.llm_client import MockLLMClient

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


def test_agent_closes_loop_and_fixes_bug(buggy_repo: Path):
    mock = MockLLMClient(script=[
        # 第 1 轮：探索仓库
        {"content": "先读取仓库和定价模块", "tool_calls": [
            {"id": "c1", "name": "list_dir", "arguments": {"path": "", "max_depth": 2}},
            {"id": "c2", "name": "read_file", "arguments": {"path": "pricing.py"}},
        ]},
        # 第 2 轮：跑测试复现失败
        {"content": "运行测试确认缺陷", "tool_calls": [
            {"id": "c3", "name": "run_command", "arguments": {"command": "python -m pytest -q"}},
        ]},
        # 第 3 轮：应用补丁修复
        {"content": "折扣比例未封顶导致负价，修复", "tool_calls": [
            {"id": "c4", "name": "apply_patch", "arguments": {"patch": PATCH}},
        ]},
        # 第 4 轮：重跑测试验证
        {"content": "验证修复", "tool_calls": [
            {"id": "c5", "name": "run_command", "arguments": {"command": "python -m pytest -q"}},
            {"id": "c6", "name": "git_diff", "arguments": {}},
        ]},
        # 第 5 轮：完成
        {"content": "测试通过，提交结果", "tool_calls": [
            {"id": "c7", "name": "finish", "arguments": {
                "summary": "修复折扣比例未封顶问题，3 项测试全部通过"}},
        ]},
    ])

    agent = CodingAgent(AgentConfig(workspace=buggy_repo, max_turns=10), llm_client=mock)
    result = agent.run("修复 test_rate_capped 失败：折扣比例超过 1 时价格不应为负")

    assert result.success, result.summary
    assert result.turns == 5
    assert "3" in result.summary or "测试" in result.summary
    assert "min(1.0, rate)" in (buggy_repo / "pricing.py").read_text()
    assert len(mock.calls) == 5
    # 验证 tool 结果按 id 回填
    turn4 = next(m for m in mock.calls if any(
        c.get("function", {}).get("name") == "finish" for c in m["messages"][-1].get("tool_calls", [])
    )) if False else mock.calls[-1]
    tool_msgs = [m for m in turn4["messages"] if m["role"] == "tool"]
    assert any(m["tool_call_id"] == "c6" for m in tool_msgs)


def test_agent_trace_records_every_step(buggy_repo: Path, tmp_path: Path):
    mock = MockLLMClient(script=[
        {"content": "", "tool_calls": [
            {"id": "c1", "name": "finish", "arguments": {"summary": "直接结束"}},
        ]},
    ])
    agent = CodingAgent(AgentConfig(workspace=buggy_repo, max_turns=5), llm_client=mock)
    result = agent.run("简单任务")
    assert result.success
    kinds = {t.get("role") for t in result.trace} | {t.get("type") for t in result.trace}
    assert {"repo_summary", "assistant", "tool", "final"} <= kinds
    out = tmp_path / "trace.json"
    result.to_trace_file(out)
    assert out.exists() and "repo_summary" in out.read_text(encoding="utf-8")
