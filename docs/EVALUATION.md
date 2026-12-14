# 评分标准对照与评测方案

## 1. 赛题优胜规则（来自官方赛题文档）

> 本赛题采用**统一任务、自动化测试、综合评分**的方式进行评审。组委会提供相同的软件工程任务及统一评测条件，在规定时间和资源限制内运行参赛 Agent。具体评测任务及隐藏测试用例不提前公开。

已公开的评分维度：

### 1.1 功能完成情况
重点考察 Agent 能否正确完成给定的软件问题解决与功能开发任务。通过**实际执行修改后的代码**并运行对应的功能验收测试进行判定。

## 2. 本作品针对评分的设计

| 评分关注点 | 本作品机制 | 如何验证 |
|---|---|---|
| 功能完成正确 | 强制"修改后跑测试"，失败自动迭代；`finish` 前最后检查 `git_diff` | 隐藏测试跑完后，验收测试通过率 |
| 真实修改代码 | `apply_patch`/`write_file` 真实落盘，非建议式输出 | 检查仓库 diff 非空且可编译 |
| 原有功能兼容 | 提示词要求保持接口兼容、不改无关代码 | 运行既有测试集无回归 |
| 可独立验证 | 全量 `trace.json` 记录每步工具调用与结果 | 组委会回放 trace 复现过程 |
| 资源/时间约束 | `max_turns`、`max_tool_calls_per_turn`、命令超时、文件读取上限 | 在限制内收敛 |

## 3. 自测方案（离线，无需模型服务）

仓库附带的测试套件用 Mock LLM 模拟了真实评测会出现的完整链路：

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests/ -q
```

`test_agent_closes_loop_and_fixes_bug` 覆盖：
1. 探索仓库（list_dir + read_file）
2. 复现缺陷（run_command 跑 pytest，拿到失败输出）
3. 定位并修复（apply_patch）
4. 验证修复（重跑测试 + git_diff 自检）
5. 提交结果（finish）

断言包括：`result.success`、轮次=5、源码确实被修改、工具结果按 tool_call_id 正确回填。

**当前结果：12 passed（9 单元测试 + 3 项真实 HTTP 协议联调）。**

### 3.1 真实 HTTP 协议联调

单元测试用注入式 mock，跳过了网络层。为此增加 `devtools/mock_infinilm_server.py`
（OpenAI 兼容本地服务）与 `tests/test_http_integration.py`，让 `LLMClient` 通过
真实 `urllib` HTTP POST 跑完整闭环，逐项验证：

- URL 路径拼接、请求头、tools/tool_choice 下发
- 模型返回字符串 `arguments` 时的解析分支
- 多轮 `tool_call_id` 回填顺序、服务端 404 的错误上报

并设硬断言：复现阶段测试必须**真失败**、修复后必须**真通过**（`"3 passed"`），
杜绝假阳性。一键复现：`python devtools/run_integration.py`。
详见 [INTEGRATION_TEST.md](INTEGRATION_TEST.md)。

## 4. 接真实 InfiniLM 的评测清单

提交前建议逐项确认：

- [ ] InfiniLM 服务已用指定模型启动，`--tool-call-parser` 与模型 chat template 匹配（如 Qwen3-Coder 用 `qwen3_coder`）
- [ ] `AGENT_LLM_BASE_URL` / `AGENT_LLM_MODEL` 指向组委会提供的服务
- [ ] 目标评测仓库放在 `--workspace` 指定目录
- [ ] 评测容器内已安装项目测试依赖（pytest 等）
- [ ] 单任务能在 `max_turns` 内收敛（可先本地调参）
- [ ] 已跑 `python devtools/run_integration.py`，协议层 HTTP 联调通过
- [ ] `trace.json` 能正常生成，便于结果复核

## 5. 参数调优建议

| 参数 | 默认 | 调优方向 |
|---|---|---|
| `max_turns` | 40 | 任务复杂可调高；追求速度可调低 |
| `temperature` | 0.2 | 代码任务宜低，保证确定性 |
| `max_tokens` | 8192 | 需容纳工具定义与长 diff，不宜过小 |
| `command_timeout` | 120s | 依测试耗时调整 |
| `max_tool_calls_per_turn` | 8 | 过多并行调用会增加上下文，酌情降低 |

## 6. 结果报告格式

运行结束后输出：

```
完成状态: 成功/未完成
执行轮次: N
<summary：改动文件、实现要点、测试结果>
执行轨迹已保存: trace.json
```
