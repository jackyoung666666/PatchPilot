# HTTP 联调说明与真实服务切换指南

## 1. 先说清楚边界

| 事项 | 状态 | 说明 |
|---|---|---|
| 连组委会真实 InfiniLM 服务器 | **做不了** | 需要你的算力账号、指定模型端点和访问权限，我没有也不应持有这些凭据 |
| 验证协议对接是否正确 | **已做完** | 搭了本地 InfiniLM 协议模拟服务，让 `LLMClient` 走**真实 HTTP 请求**跑完整链路 |
| 切换真实服务后的联调 | **留给你** | 只需改 4 个环境变量，本文档第 5 节给出逐步操作 |

一句话：真实模型能力评测只能你在组委会环境做；但"代码能不能正确跟 InfiniLM 说话"这件事，已经用真实 HTTP 验证过了，不是纸面推断。

## 2. 为什么单元测试不够

原来的 `MockLLMClient` 是直接注入 Python 对象的，跳过了 HTTP 层，所以以下真实联调才暴露的问题它一个都发现不了：

- `base_url` 与 `/chat/completions` 路径拼错
- 请求头 `Content-Type` / `Authorization` 缺失或格式不对
- `tools` / `tool_choice` / `model` 字段没真正发出去
- 模型返回的 `arguments` 是 **JSON 字符串**而非 dict，解析分支是否走到
- 多轮 `tool_call_id` 回填顺序是否正确
- 服务端报错（404/500）客户端能否正确上报

## 3. 联调架构

```
CodingAgent（真实主循环）
    │  llm.chat(messages, tools)
    ▼
LLMClient（真实 urllib HTTP POST）        ← 被测对象
    │  POST /v1/chat/completions
    │  Content-Type: application/json
    │  Authorization: Bearer <key>
    ▼
本地 Mock InfiniLM 服务（http.server）     ← devtools/mock_infinilm_server.py
    │  按对话进度返回预置 tool_calls
    │  arguments 以 JSON 字符串下发（与真实模型一致）
    ▼
ToolRegistry 真实执行 8 个工具 → 结果回填 → 下一轮 HTTP 请求
```

## 4. 已完成的联调与结果

### 4.1 一键演示

```bash
cd 启元大赛-智能体赛道
python devtools/run_integration.py
```

真实输出关键片段（可直接截图作为提交材料）：

```
--- HTTP 请求流水（真实 urllib 请求）---
  #1 POST /v1/chat/completions  model=mock-qwen3-coder  tools=8  auth=Bearer integration-test-key
  #2 POST /v1/chat/completions  ...
  #5 POST /v1/chat/completions  ...

轮2 工具 run_command [ERR]  原因: 命令退出码 1
      FAILED test_pricing.py::test_rate_capped - assert -50.0 == 0.0
轮3 工具 apply_patch [OK]
轮4 工具 run_command [OK]
轮5 工具 finish [OK]

--- 最终验证 ---
  退出码=0
  3 passed in 0.00s
  成功=True  轮次=5
轨迹已保存: devtools/integration_trace.json
```

### 4.2 自动化测试

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests/ -q
# 12 passed
```

其中 `tests/test_http_integration.py` 的 3 个用例覆盖：

| 用例 | 验证内容 |
|---|---|
| `test_http_client_closes_loop_over_real_network` | 真实 HTTP 驱动完整闭环；**硬断言**：测试先真失败、修复后真通过（`"3 passed"`） |
| `test_http_protocol_details_are_correct` | 路径、请求头、tools 数量、`tool_choice`、字符串 `arguments`、`tool_call_id` 回填顺序 |
| `test_client_reports_bad_endpoint` | 错误端点返回 404 时，客户端抛出 `RuntimeError` 而非静默失败 |

> 联调中发现并修复过一个真实缺陷：当前沙箱的 pytest 被损坏的 pylama 插件拖累（缺 `pkg_resources`，退出码 3），导致"测试通过"是假象。现已给 `AgentConfig` 增加 `env` 字段隔离插件，并加了硬断言防止假阳性。这正是联调的价值。

## 5. 切换到真实 InfiniLM（你要做的）

拿到组委会算力账号和模型端点后：

### 5.1 设置环境变量

```bash
export AGENT_LLM_BASE_URL="http://<组委会服务地址>:<端口>/v1"
export AGENT_LLM_MODEL="<赛题指定模型名>"
export AGENT_LLM_API_KEY="<组委会分配的 key>"
export AGENT_TOOL_PARSER="<模型对应的 tool-call-parser>"
```

四个变量与代码字段的对应关系：

| 环境变量 | 代码字段 | 作用 |
|---|---|---|
| `AGENT_LLM_BASE_URL` | `LLMConfig.base_url` | 服务根地址，代码自动拼 `/chat/completions` |
| `AGENT_LLM_MODEL` | `LLMConfig.model` | 请求体里的 `model` |
| `AGENT_LLM_API_KEY` | `LLMConfig.api_key` | `Authorization: Bearer <key>` |
| `AGENT_TOOL_PARSER` | `LLMConfig.tool_call_parser` | 记录用；须与服务端启动参数一致 |

### 5.2 确认 tool-call-parser

`--tool-call-parser` 必须与指定模型的 chat template 匹配，否则模型返回的 `tool_calls` 格式会解析失败。例如 Qwen3-Coder 通常是 `qwen3_coder`；**具体以 InfiniLM / vLLM 官方文档和赛题通知为准**，不要照抄默认值。

### 5.3 跑真实任务

```bash
python -m agent \
  --task "修复 test_rate_capped：折扣比例超过 1 时价格不应为负" \
  --workspace /path/to/评测仓库 \
  --trace trace.json
```

### 5.4 真实联调 Checklist

- [ ] 服务已启动，`curl http://<地址>/v1/models` 能返回模型列表
- [ ] 4 个环境变量已设置，`AGENT_LLM_BASE_URL` 以 `/v1` 结尾、不再重复拼路径
- [ ] `--tool-call-parser` 与模型匹配
- [ ] 评测仓库在 `--workspace` 目录，且已安装测试依赖
- [ ] 先跑 `python -m agent --task "读一下仓库结构" --dry-run` 验证连通性
- [ ] 单任务能在 `max_turns=40` 内收敛，超时调 `--max-turns`
- [ ] `trace.json` 正常生成，能回放每步工具调用
- [ ] 截图保存：HTTP 连通、一次完整闭环、最终测试结果

## 6. 常见问题排查

| 现象 | 可能原因 | 处理 |
|---|---|---|
| `Connection refused` | 服务未启动 / 端口错 / 容器网络隔离 | 先 `curl` 测端点；确认 base_url 主机与端口 |
| `401 Unauthorized` | api_key 错或未设置 | 检查 `AGENT_LLM_API_KEY`；有的服务用 `EMPTY` |
| `404 no endpoint` | base_url 少写或多写 `/v1`、`/chat/completions` | 代码固定拼 `/chat/completions`；base_url 以 `/v1` 结尾即可 |
| 模型不返回 `tool_calls` | parser 不匹配 / 提示词未说明工具用法 | 换 `--tool-call-parser`；检查 `agent/prompts.py` 工具说明 |
| `arguments` 解析为空 | 模型返回非标准 JSON 或被截断 | 看 `trace.json` 里 assistant 原始内容；增大 `max_tokens` |
| 测试命令退出码 3 | pytest 插件损坏 | 用 `AgentConfig(env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD":"1"})` |
| 循环到 `max_turns` 不结束 | 模型反复调用无效工具 | 降 `temperature`；检查工具参数 schema 是否清晰 |
