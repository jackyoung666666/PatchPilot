# 参考来源

本作品实现与文档参考以下公开资料，特此列出。

## 赛事官方

1. 2026 秋季启元人工智能大赛主页（赛程、赛道、奖金、参赛要求）  
   https://www.infinitensor.com/contests/autumn2026
2. 官方赛题文档（Agent 赛道赛题一：仓库级自主功能开发智能体，任务要求与优胜规则）  
   https://gxtctab8no8.feishu.cn/wiki/FyuWwTtz8iwE8CkszTQcV7KNnkf
3. 赛氪赛事详情页（中期报告命名与提交要求、评审期安排）  
   https://m.saikr.com/vse/autumn2026

## 框架与技术

4. InfiniTensor/InfiniLM 仓库 README（推理引擎使用方式、推理服务启动、工具调用说明）  
   https://github.com/InfiniTensor/InfiniLM
5. InfiniLM 工具调用手册（Chat Completions 的 tools/tool_calls 协议、tool_call_parser 列表）  
   https://github.com/InfiniTensor/InfiniLM/blob/main/docs/tool-calling.md
6. OpenAI Chat Completions API 文档（tools / function calling 消息格式）  
   https://platform.openai.com/docs/guides/function-calling

## 方法与工具

7. apply_patch 补丁协议（受 OpenAI Codex apply_patch 工具启发，本作品实现为自解析版本）
8. Python 标准库：`urllib.request`（HTTP 客户端）、`subprocess`（命令执行）、`unittest` 与 `pytest`（测试）
9. ReAct 范式：Yao et al., "ReAct: Synergizing Reasoning and Acting in Language Models", ICLR 2023

## 许可证说明

- 本作品代码为参赛用途原创实现。
- InfiniLM、NineToothed、InfiniOps、InfiniTrain 等框架归其各自权利人所有，使用遵循其开源许可证。
- 第三方参考资料仅用于方法借鉴，未直接复制其受版权保护的代码。
