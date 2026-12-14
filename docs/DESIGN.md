# 架构设计与技术亮点

## 1. 总体架构

```
自然语言任务 + 代码仓库
        │
        ▼
┌─────────────────────────────────────────────────────┐
│  repo.py：仓库扫描 → 结构/语言/入口/测试摘要          │
└───────────────────────┬─────────────────────────────┘
                        ▼
┌─────────────────────────────────────────────────────┐
│  prompts.py：系统提示词（工作流 + 纪律）              │
│  + 任务模板（任务 + 仓库摘要）                        │
└───────────────────────┬─────────────────────────────┘
                        ▼
        ┌─────────────── ReAct 主循环（agent.py） ───────────────┐
        │                                                        │
        │   messages ──► LLMClient ──► InfiniLM (Chat Completions)│
        │       ▲                              │                 │
        │       │                              ▼ tool_calls       │
        │       │                      ToolRegistry.execute()     │
        │       └──────── tool 结果按 tool_call_id 回填 ◄────────┘
        │                                                        │
        │   终止条件：finish 工具 / max_turns                      │
        └────────────────────────────────────────────────────────┘
                        ▼
              AgentResult（summary + trace.json）
```

## 2. 关键模块职责

### 2.1 协议层（llm_client.py）
- 用 Python 标准库 `urllib` 实现，不依赖 `openai` SDK，评测环境零额外依赖即可跑。
- 请求体遵循 OpenAI Chat Completions：`model`、`messages`、`tools`、`tool_choice`。
- 解析返回的 `tool_calls`：兼容 `arguments` 为 JSON 字符串或对象，失败时降级为空字典。
- 指数退避重试（3 次）应对评测服务瞬时抖动。
- `MockLLMClient` 支持按脚本注入响应，使全流程可离线测试。

### 2.2 工具层（tools/）
| 工具 | 能力 | 安全设计 |
|---|---|---|
| `list_dir` | 目录树，跳过 `.git`/`node_modules` 等 | 深度限制、条数上限 |
| `read_file` | 带行号的文本读取 | 路径越界拦截、字节上限、编码容错 |
| `grep` | 关键词定位 | 结果上限、跳过无关目录 |
| `write_file` | 新增/整体重写文件 | dry-run 支持 |
| `apply_patch` | unified diff 应用 | **先全量校验再统一应用**、上下文滑动匹配容忍行号偏移 |
| `git_diff` | 改动自检 | 只读 |
| `run_command` | 构建/测试执行 | 命令白名单、危险命令黑名单、超时终止 |
| `finish` | 提交结果 | 需显式调用才算成功 |

**apply_patch 的原子性**是稳定性关键：解析出的所有 action 先逐一校验（待更新文件是否存在、待新增文件是否已存在），全部通过才执行；任一 hunk 上下文不匹配则整体回滚，不会出现"改了一半"的脏状态。

### 2.3 仓库理解（repo.py）
扫描文件树、统计语言分布、识别入口文件/测试文件/构建配置，生成结构化摘要注入首轮消息，让 Agent 在不知仓库全貌时也能快速定位。

### 2.4 主循环（agent.py）
- 最多 `max_turns`（默认 40）轮，每轮最多 8 次工具调用。
- 助手消息严格按 OpenAI 格式构造 `tool_calls`（含 `id`/`type`/`function`）。
- 每个工具结果以 `role: tool` + `tool_call_id` 回填，满足 InfiniLM 服务端对调用 ID 的校验要求。
- 全量 trace 落盘，含每轮的 content、tool_calls、usage、工具输入输出。

## 3. 面向赛题五类能力的覆盖

| 赛题要求 | 对应实现 |
|---|---|
| 代码仓库理解 | `repo.py` + `list_dir`/`read_file`/`grep` |
| 问题分析与任务规划 | 系统提示词工作流第 2 步 + 模型推理链 |
| 自主代码开发与修复 | `apply_patch`/`write_file`，真实落盘修改 |
| 自动化测试与迭代 | `run_command` + 失败结果回填 + 循环修复 |
| 开发结果输出 | `finish` 总结 + `trace.json` 完整记录 |

## 4. 已知边界与改进方向

- 当前 `run_command` 依赖组委会评测容器中已安装相应测试命令；若缺失会如实报错。
- 补丁格式为自定义的 `*** Begin Patch` 协议（受 OpenAI apply_patch 启发），对极端复杂的多行 diff 支持有限；后续可扩展为标准 unified diff 解析。
- 未引入长期记忆与多 Agent 协作；单 Agent 闭环已覆盖赛题一核心要求。
- 提示词可按指定模型的 chat template 微调工具调用示例，进一步提升命中率。
