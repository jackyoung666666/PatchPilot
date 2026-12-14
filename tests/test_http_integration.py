"""真实 HTTP 联调测试：让 LLMClient 走完整 HTTP 链路，而非注入 mock 对象。

覆盖单元测试跳过的协议层：
  * URL 路径拼接（base_url + /chat/completions）
  * 请求头 Content-Type / Authorization
  * tools / tool_choice / model 字段下发
  * 模型 arguments 为 JSON 字符串时的解析分支
  * 多轮 tool_call_id 回填顺序
  * HTTP 404 等错误能否被客户端正确上报
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.agent import CodingAgent
from agent.config import AgentConfig, LLMConfig
from agent.llm_client import LLMClient
from devtools.mock_infinilm_server import (
    start_mock_server,
    stop_mock_server,
)

# 隔离当前环境里损坏的 pylama 插件（缺 pkg_resources 会让 pytest 退出码 3）
CLEAN_ENV = {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}


@pytest.fixture
def mock_server():
    server, thread = start_mock_server()
    yield server
    stop_mock_server(server, thread)


def _config_for(server, key: str = "itest-key") -> LLMConfig:
    port = server.server_address[1]
    return LLMConfig(
        base_url=f"http://127.0.0.1:{port}/v1",
        model="mock-qwen3-coder",
        api_key=key,
        max_retries=1,
        timeout=30,
    )


def test_http_client_closes_loop_over_real_network(buggy_repo: Path, mock_server):
    """端到端：真实 HTTP 请求驱动 Agent 完成 探索→复现→修复→验证→提交。"""
    agent = CodingAgent(
        AgentConfig(workspace=buggy_repo, max_turns=12, env=CLEAN_ENV),
        llm_client=LLMClient(_config_for(mock_server)),
    )
    result = agent.run("修复 test_rate_capped：折扣比例超过 1 时价格不应为负")

    assert result.success, result.summary
    assert result.turns == 5
    assert "HTTP 联调" in result.summary
    # 代码真的被改了
    assert "min(1.0, rate)" in (buggy_repo / "pricing.py").read_text(encoding="utf-8")
    # 真实发出了 5 次 HTTP 请求
    assert len(mock_server.requests) == 5
    # 硬断言：测试真的先失败、后通过（防止环境插件干扰造成假阳性）
    runs = [
        t for t in result.trace
        if t.get("role") == "tool" and t.get("name") == "run_command"
    ]
    assert len(runs) == 2
    assert runs[0].get("error"), "复现阶段测试应当失败"
    assert not runs[1].get("error"), f"修复后测试应当通过: {runs[1].get('error')}"
    assert "3 passed" in runs[1]["result"], runs[1]["result"][-500:]


def test_http_protocol_details_are_correct(buggy_repo: Path, mock_server):
    """协议细节：请求头、字段、字符串 arguments、tool_call_id 回填。"""
    agent = CodingAgent(
        AgentConfig(workspace=buggy_repo, max_turns=12, env=CLEAN_ENV),
        llm_client=LLMClient(_config_for(mock_server, key="secret-key")),
    )
    assert agent.run("修复折扣缺陷").success

    reqs = mock_server.requests
    # 1) 路径与请求头
    assert all(r["path"] == "/v1/chat/completions" for r in reqs)
    assert all(r["headers"]["Content-Type"] == "application/json" for r in reqs)
    assert all(r["headers"]["Authorization"] == "Bearer secret-key" for r in reqs)

    # 2) 首轮请求携带完整 tools 与 tool_choice
    first = reqs[0]["payload"]
    assert first["model"] == "mock-qwen3-coder"
    assert len(first["tools"]) == 8
    assert first["tool_choice"] == "auto"

    # 3) 第二轮请求里：assistant 的 arguments 是 JSON 字符串（真实模型行为）
    second_msgs = reqs[1]["payload"]["messages"]
    assistant = next(
        m for m in second_msgs if m["role"] == "assistant" and "tool_calls" in m
    )
    arg0 = assistant["tool_calls"][0]["function"]["arguments"]
    assert isinstance(arg0, str), f"arguments 应为字符串，实际 {type(arg0)}"

    # 4) tool_call_id 按顺序回填（第 1 步返回 call_0_0 / call_0_1）
    tool_ids = [m["tool_call_id"] for m in second_msgs if m["role"] == "tool"]
    assert tool_ids[-2:] == ["call_0_0", "call_0_1"]

    # 5) 第 5 轮请求尾部新增的是第 4 步的两个工具结果（历史 tool 消息会累积）
    fifth_msgs = reqs[4]["payload"]["messages"]
    ids5 = [m["tool_call_id"] for m in fifth_msgs if m["role"] == "tool"]
    assert ids5[-2:] == ["call_3_0", "call_3_1"]


def test_client_reports_bad_endpoint(buggy_repo: Path, mock_server):
    """错误端点：404 应被客户端转成 RuntimeError，而不是静默失败。"""
    cfg = _config_for(mock_server)
    cfg.base_url = cfg.base_url.replace("/v1", "/wrong")  # 拼出不存在的路径
    agent = CodingAgent(
        AgentConfig(workspace=buggy_repo, max_turns=3),
        llm_client=LLMClient(cfg),
    )
    with pytest.raises(RuntimeError, match="LLM 请求失败"):
        agent.run("这个任务应当因端点错误而失败")
