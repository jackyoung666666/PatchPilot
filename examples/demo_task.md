# 演示任务示例

用一个含真实缺陷的仓库演示 Agent 的完整闭环。本示例即 `tests/conftest.py` 中的 fixture。

## 目标仓库

```
repo/
├── pricing.py          # 待修复
└── test_pricing.py     # 验收测试
```

`pricing.py`（有缺陷）：

```python
def discounted_price(price: float, rate: float) -> float:
    """返回折后价，rate 为折扣比例(0~1)。"""
    return price * (1 - rate)
```

缺陷：当 `rate > 1`（如 1.5）时返回负数价格，违反业务约束。

## 交给 Agent 的任务

```
修复 test_rate_capped 失败：折扣比例超过 1 时价格不应为负
```

## 期望闭环

| 轮次 | Agent 动作 | 对应工具 |
|---|---|---|
| 1 | 查看仓库结构、读取 pricing.py | `list_dir`, `read_file` |
| 2 | 运行测试，看到 test_rate_capped 失败 | `run_command` |
| 3 | 分析根因：折扣比例未封顶，应用补丁 | `apply_patch` |
| 4 | 重跑测试（3 项全过）、检查 diff | `run_command`, `git_diff` |
| 5 | 提交结果总结 | `finish` |

## 运行

```bash
python -m agent \
  --task "修复 test_rate_capped 失败：折扣比例超过 1 时价格不应为负" \
  --workspace /path/to/repo \
  --trace trace.json
```

该闭环已在 `tests/test_agent.py::test_agent_closes_loop_and_fixes_bug` 中用 Mock LLM 完整验证，无需真实模型服务即可复现。
