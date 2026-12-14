"""Fireworks / Nexus 接入自检：验证环境变量、端点、模型与 tool_calls 能力。

用法：
    source fireworks.env.example   # 或手动 export 4 个变量
    python devtools/check_fireworks.py

只发 1~2 个最小请求，省 token。失败会给出针对性排查建议。
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# 允许从项目任意位置运行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.config import LLMConfig  # noqa: E402

REQUIRED = {
    "AGENT_LLM_BASE_URL": "https://api.fireworks.ai/inference/v1",
    "AGENT_LLM_MODEL": "accounts/fireworks/models/<模型名>",
    "AGENT_LLM_API_KEY": "<你的 Fireworks API Key>",
}

ECHO_TOOL = {
    "type": "function",
    "function": {
        "name": "echo",
        "description": "原样返回输入的文本，用于测试工具调用能力。",
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "要返回的文本"}},
            "required": ["text"],
        },
    },
}


def say(icon: str, msg: str) -> None:
    print(f"{icon} {msg}")


def check_env() -> LLMConfig | None:
    say("🔍", "步骤 1/4：检查环境变量")
    missing = [k for k in REQUIRED if not os.getenv(k)]
    if missing:
        for k in missing:
            say("❌", f"  缺少 {k}，示例值：{REQUIRED[k]}")
        say("💡", "  先执行：source fireworks.env.example，并把 <...> 换成真实值")
        return None
    for k in REQUIRED:
        val = os.getenv(k, "")
        shown = val[:12] + "..." if k.endswith("API_KEY") and len(val) > 12 else val
        say("✅", f"  {k} = {shown}")
    return LLMConfig()


def post(cfg: LLMConfig, payload: dict, url: str) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=cfg.timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_connect(cfg: LLMConfig) -> bool:
    say("🔍", "步骤 2/4：连通性 + 模型名")
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    say("ℹ️", f"  请求地址：{url}")
    payload = {
        "model": cfg.model,
        "messages": [{"role": "user", "content": "只回复一个字：好"}],
        "max_tokens": 16,
    }
    t0 = time.time()
    try:
        raw = post(cfg, payload, url)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        if exc.code == 401:
            say("❌", "  401 Unauthorized：API Key 无效或未设置")
            say("💡", "  到 Fireworks 控制台重新创建 API Key，检查 AGENT_LLM_API_KEY")
        elif exc.code == 404:
            say("❌", "  404 Not Found：模型名不对或端点不对")
            say("💡", "  到 Fireworks 控制台模型目录复制准确模型名（accounts/fireworks/models/...）")
        elif exc.code == 429:
            say("❌", "  429 Too Many Requests：限流")
            say("💡", "  等几十秒再试，或降低请求频率")
        else:
            say("❌", f"  HTTP {exc.code}：{detail}")
        return False
    except urllib.error.URLError as exc:
        say("❌", f"  网络不可达：{exc.reason}")
        say("💡", "  检查是否能访问 api.fireworks.ai，必要时配置网络代理")
        return False
    except Exception as exc:  # noqa: BLE001
        say("❌", f"  请求异常：{type(exc).__name__}: {exc}")
        return False
    dt = time.time() - t0
    say("✅", f"  连通成功，耗时 {dt:.2f}s")
    try:
        content = raw["choices"][0]["message"].get("content")
    except (KeyError, IndexError):
        say("❌", f"  响应结构异常：{json.dumps(raw, ensure_ascii=False)[:300]}")
        return False
    say("✅", f"  模型回复：{content!r}")
    usage = raw.get("usage") or {}
    if usage:
        say("ℹ️", f"  token 用量：{usage}")
    return True


def check_tool_calls(cfg: LLMConfig) -> bool:
    say("🔍", "步骤 3/4：tool_calls 能力（Agent 改代码的关键）")
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": "你必须使用提供的工具来回答。"},
            {"role": "user", "content": "请调用 echo 工具，传入文本 'ping'。"},
        ],
        "tools": [ECHO_TOOL],
        "tool_choice": {"type": "function", "function": {"name": "echo"}},
        "max_tokens": 128,
    }
    try:
        raw = post(cfg, payload, url)
    except Exception as exc:  # noqa: BLE001
        say("❌", f"  请求异常：{type(exc).__name__}: {exc}")
        return False
    try:
        message = raw["choices"][0]["message"]
    except (KeyError, IndexError):
        say("❌", f"  响应结构异常：{json.dumps(raw, ensure_ascii=False)[:300]}")
        return False
    calls = message.get("tool_calls") or []
    if not calls:
        say("⚠️", "  模型没有返回标准 tool_calls 字段")
        say("ℹ️", f"  原始 message：{json.dumps(message, ensure_ascii=False)[:400]}")
        say("💡", "  可能模型不支持工具调用，或工具格式塞在 content 里。把这段原始内容发给开发者调 parser。")
        return False
    fn = calls[0].get("function", {})
    args = fn.get("arguments")
    ok = fn.get("name") == "echo" and isinstance(args, (str, dict))
    if ok:
        say("✅", f"  工具调用正常：name={fn.get('name')}, arguments={args}")
        say("✅", "  Agent 可以直接使用这个模型改代码")
    else:
        say("⚠️", f"  工具调用格式异常：{json.dumps(calls[0], ensure_ascii=False)[:300]}")
        say("💡", "  把这段内容发给开发者检查 parser")
    return ok


def main() -> None:
    print("=" * 60)
    print("Fireworks / Nexus 接入自检")
    print("=" * 60)
    cfg = check_env()
    if cfg is None:
        raise SystemExit(1)
    print()
    if not check_connect(cfg):
        raise SystemExit(1)
    print()
    tool_ok = check_tool_calls(cfg)
    print()
    say("🔍", "步骤 4/4：结论")
    if tool_ok:
        say("🎉", "  全部通过！可以跑完整任务了：")
        say("ℹ️", '  python -m agent --task "修复 test_rate_capped：折扣比例超过 1 时价格不应为负" \\')
        say("ℹ️", "    --workspace /path/to/仓库 --trace trace-fireworks.json")
        raise SystemExit(0)
    say("⚠️", "  连通正常，但工具调用需要确认；请把步骤 3 的原始响应发给开发者。")
    raise SystemExit(2)


if __name__ == "__main__":
    main()
