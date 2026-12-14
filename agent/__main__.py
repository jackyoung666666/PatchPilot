"""CLI 入口：python -m agent --task "..." --workspace /path/to/repo"""

from __future__ import annotations

import argparse
from pathlib import Path

from .agent import CodingAgent
from .config import LLMConfig, load_config


def main() -> None:
    parser = argparse.ArgumentParser(description="自主功能开发智能体")
    parser.add_argument("--task", required=True, help="自然语言软件工程任务")
    parser.add_argument("--workspace", default=".", help="目标代码仓库路径")
    parser.add_argument("--max-turns", type=int, default=40)
    parser.add_argument("--dry-run", action="store_true", help="只输出计划不修改文件")
    parser.add_argument("--trace", default="", help="执行轨迹输出路径（JSON）")
    args = parser.parse_args()

    config = load_config(args.workspace, max_turns=args.max_turns, apply_patch=not args.dry_run)
    if args.trace:
        config.trace_path = Path(args.trace)

    agent = CodingAgent(config, LLMConfig())
    result = agent.run(args.task)

    print("=" * 60)
    print(f"完成状态: {'成功' if result.success else '未完成'}")
    print(f"执行轮次: {result.turns}")
    print("-" * 60)
    print(result.summary)
    print("=" * 60)

    if config.trace_path:
        result.to_trace_file(config.trace_path)
        print(f"执行轨迹已保存: {config.trace_path}")

    raise SystemExit(0 if result.success else 1)


if __name__ == "__main__":
    main()
