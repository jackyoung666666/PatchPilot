# PatchPilot

**会自动修 Bug 的开源智能体** —— 给一个代码仓库和一句自然语言任务，它自己把 Bug 改好并跑通测试。

> 面向开源项目维护者与独立开发者：让重复、细碎的小 Bug 修复不再占用人工时间。

![PatchPilot 架构](PatchPilot-架构图.png)

## 它能做什么

给定一个代码仓库和一句任务（例如"修复折扣比例超过 1 时价格为负的缺陷"），PatchPilot 会：

1. 自主扫描仓库结构，识别语言、入口与测试文件（`agent/repo.py`）
2. 通过 `list_dir` / `read_file` / `grep` 定位相关模块与问题根因
3. 用 `apply_patch` / `write_file` **真实修改代码**（不是只给建议）
4. 用 `run_command` 运行测试，分析失败输出并迭代修复
5. 调用 `finish` 提交结果，输出完整可追溯的执行轨迹（`trace.json`）

## 核心设计

| 模块 | 说明 |
|---|---|
| `agent/llm_client.py` | 纯标准库实现 OpenAI 兼容 Chat Completions + tool_calls，零额外依赖 |
| `agent/tools/` | 8 个工具（读文件 / grep / 写文件 / 补丁 / git diff / 跑命令 / finish 等），带路径越界拦截、命令白名单、原子补丁 |
| `agent/agent.py` | ReAct 风格 tool-calls 主循环：思考 → 调工具 → 观察 → 再决策，直到测试通过 |
| `agent/repo.py` | 仓库扫描与结构化摘要，让 Agent 快速理解陌生代码库 |

**模型可插拔**：基于标准 OpenAI 协议，可接 Fireworks / Nexus、任意开放权重模型或本地模型，换后端只改环境变量。

## 快速开始

```bash
# 1. 配置模型（以 Fireworks 为例）
cp fireworks.env.example .env
# 编辑 .env，填入你的 API Key 和模型名
source .env

# 2. 连通性自检（只发 1~2 个最小请求）
python devtools/check_fireworks.py

# 3. 跑一个修 bug 任务
python -m agent \
  --task "修复 test_rate_capped：折扣比例超过 1 时价格不应为负" \
  --workspace /path/to/目标仓库 \
  --trace trace.json
```

不接真实模型也能离线体验闭环：

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests/ -q
# 12 passed：含单元测试 + 真实 HTTP 联调
```

## 测试

- **12 项测试全部通过**：9 项单元/闭环测试 + 3 项真实 HTTP 协议联调
- 端到端测试用含真实缺陷的仓库，走完"探索 → 复现失败 → 打补丁 → 重跑通过"全流程
- `devtools/mock_infinilm_server.py` 本地模拟 OpenAI 兼容服务，验证协议对接链路

## 文档

- `docs/DESIGN.md` —— 架构设计
- `docs/EVALUATION.md` —— 评测方案与结果
- `docs/INTEGRATION_TEST.md` —— 模型接入与联调指南

## 说明

本项目为开源作品，可供学习与技术交流。所有输出基于工具调用与测试结果，不构成任何专业建议。

## License

MIT
