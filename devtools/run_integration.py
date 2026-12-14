"""一键 HTTP 联调演示：真实 HTTP 请求驱动 Agent 修 bug，并打印全过程。

用法：
    python devtools/run_integration.py

产物：
  * 终端逐轮打印 HTTP 请求与工具执行（可直接截图作为提交材料）
  * devtools/integration_trace.json（完整执行轨迹）

注意：本脚本连的是本地协议模拟服务，验证的是「协议对接是否正确」，
不是真实模型能力评测。真实评测请在拿到组委会算力后按 docs/INTEGRATION_TEST.md 切换。
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

# 允许直接从 devtools/ 目录运行本脚本
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.agent import CodingAgent
from agent.config import AgentConfig, LLMConfig
from agent.llm_client import LLMClient
from devtools.mock_infinilm_server import (
    start_mock_server,
    stop_mock_server,
)


def make_buggy_repo(root: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / "pricing.py").write_text(
        "def discounted_price(price: float, rate: float) -> float:\n"
        "    \"\"\"返回折后价，rate 为折扣比例(0~1)。\"\"\"\n"
        "    return price * (1 - rate)\n",
        encoding="utf-8",
    )
    (root / "test_pricing.py").write_text(
        "from pricing import discounted_price\n\n\n"
        "def test_half():\n"
        "    assert discounted_price(100.0, 0.5) == 50.0\n\n\n"
        "def test_full():\n"
        "    assert discounted_price(100.0, 1.0) == 0.0\n\n\n"
        "def test_rate_capped():\n"
        "    assert discounted_price(100.0, 1.5) == 0.0\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t.com", "-c", "user.name=t", "commit", "-qm", "init"],
        cwd=root,
        check=True,
    )
    return root


def main() -> None:
    server, thread = start_mock_server()
    port = server.server_address[1]
    trace_path = Path(__file__).parent / "integration_trace.json"

    print("=" * 70)
    print("HTTP 联调演示：本地 InfiniLM 协议模拟服务")
    print(f"服务地址: http://127.0.0.1:{port}/v1/chat/completions")
    print("=" * 70)

    with tempfile.TemporaryDirectory(prefix="qiyuan-itest-") as td:
        repo = make_buggy_repo(Path(td))
        print("\n[1/3] 目标仓库（含真实缺陷）已就绪:", repo.name)
        print("      test_rate_capped: 折扣率 1.5 时应返回 0，原实现返回 -50")

        cfg = LLMConfig(
            base_url=f"http://127.0.0.1:{port}/v1",
            model="mock-qwen3-coder",
            api_key="integration-test-key",
            max_retries=1,
            timeout=30,
        )
        # 隔离当前沙箱里损坏的 pylama 插件（缺 pkg_resources，会让 pytest 退出码 3）
        clean_env = {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
        agent = CodingAgent(
            AgentConfig(
                workspace=repo,
                max_turns=12,
                trace_path=trace_path,
                env=clean_env,
            ),
            llm_client=LLMClient(cfg),
        )
        print("\n[2/3] 开始 Agent 闭环（探索 → 复现 → 修复 → 验证 → 提交）\n")

        result = agent.run("修复 test_rate_capped：折扣比例超过 1 时价格不应为负")
        result.to_trace_file(trace_path)

        print("\n--- HTTP 请求流水（真实 urllib 请求）---")
        for i, r in enumerate(server.requests, 1):
            p = r["payload"]
            n_calls = len(p.get("messages", []))
            print(
                f"  #{i} POST {r['path']}  model={p.get('model')}  "
                f"tools={len(p.get('tools', []))}  "
                f"messages={n_calls}  auth={r['headers']['Authorization']}"
            )

        print("\n--- Agent 执行轨迹 ---")
        for t in result.trace:
            kind = t.get("type") or t.get("role")
            if kind == "assistant":
                names = [c["name"] for c in t.get("tool_calls", [])]
                print(f"  轮{t.get('turn')} 助手 → 调用工具: {names}")
            elif kind == "tool":
                ok = "OK" if not t.get("error") else "ERR"
                print(f"  轮{t.get('turn')} 工具 {t['name']} [{ok}] {t['tool_call_id']}")
                if t.get("error"):
                    print(f"      原因: {t['error']}")
                    print(f"      输出: {str(t.get('result'))[-300:].strip()}")

        print("\n--- 最终验证 ---")
        verify_env = os.environ.copy()
        verify_env.update(clean_env)
        check = subprocess.run(
            ["python", "-m", "pytest", "-q"],
            cwd=repo,
            capture_output=True,
            text=True,
            env=verify_env,
        )
        print(f"  退出码={check.returncode}")
        print("  " + (check.stdout + check.stderr).strip().replace("\n", "\n  "))
        print("  改后源码:", (repo / "pricing.py").read_text(encoding="utf-8").strip().replace("\n", " | "))
        print(f"\n  Agent 结论: {result.summary}")
        print(f"  成功={result.success}  轮次={result.turns}")
        print(f"\n[3/3] 轨迹已保存: {trace_path}")

    stop_mock_server(server, thread)
    print("=" * 70)
    print("联调完成。以上输出可直接截图作为「测试结果」提交材料。")
    print("=" * 70)


if __name__ == "__main__":
    main()
