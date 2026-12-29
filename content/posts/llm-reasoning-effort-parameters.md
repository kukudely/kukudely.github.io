+++
title = "大模型 API 的思考强度参数对比与适配"
description = "对比 OpenAI、Anthropic、Gemini、DeepSeek、通义千问、火山方舟与智谱 GLM 的思考开关、强度档位、Token 预算及多轮回传边界，整理多模型网关的参数适配方法。"
date = '2026-12-29T00:00:00+08:00'
draft = false
tags = ["LLM", "推理参数", "OpenAI", "Anthropic", "Gemini", "DeepSeek"]
+++

接入推理模型后，工程上很快会遇到一对拉扯：简单分类、摘要和路由如果走满深度思考，首字延迟和 Token 成本会成倍上升；复杂排障、代码重构和多步 Agent 规划如果思考过浅，正确率和工具调用稳定性又会明显下降。

主流大模型服务都提供了调节思考行为的 API 参数，但在控制范式、字段路径、档位枚举、默认值、关闭能力和多轮回传规则上存在明显分歧。切模型时如果直接透传旧参数，轻则静默失效，重则批量触发 `HTTP 400`。

本文基于 **2026 年 12 月** 各家官方文档，对比 **OpenAI、Anthropic Claude、Google Gemini、DeepSeek、阿里云百炼（通义千问 Qwen）、火山方舟（豆包 Doubao）与智谱 BigModel（GLM）** 七家接口的思考强度参数设计，再从多模型网关的角度讨论常见坑点与适配方式。具体模型的可用档位和默认行为会随版本更新变化，上线前仍应按目标模型与端点逐项核对。

## 两种控制范式：离散档位与 Token 预算

观察各家接口近两年的演进，思考强度的控制方式主要分化为两条路线，行业重心已经明显向“自适应思考 + 离散档位”收敛。

**固定 Token 预算（Budget）**：由调用方显式给出推理 Token 预算，例如早期 Anthropic Extended Thinking 的 `thinking.budget_tokens`、Gemini 2.5 的 `thinkingBudget`，以及阿里云百炼当前的 `thinking_budget`。这种方式看似直观，落地时容易暴露三个问题：简单问题容易被迫消耗多余思考 Token，复杂问题则可能思考到一半触及上限；预算数值绑定具体模型的思维链风格，跨模型复用意义不大；在支持前缀缓存的接口中，中途修改预算还可能击穿缓存。

**自适应思考 + 离散强度档位（Effort / Level）**：把“是否思考、思考多久”交给模型按输入难度自行判断，调用方通过 `low`、`medium`、`high`、`xhigh`、`max` 等档位调节投入倾向。OpenAI 从早期推理模型就采用档位制；Anthropic 已在 Claude 4.7 及后续模型中彻底弃用并拒绝 `budget_tokens`，全面转向 `adaptive` 与 `output_config.effort`；Google 在 Gemini 3、Gemini 4 系列以 `thinking_level` 取代 `thinkingBudget`；DeepSeek、火山方舟和智谱 GLM 也先后在开关字段之外补齐了 `reasoning_effort`。

把单次请求里与思考有关的字段拆开看，通常涵盖三个层次：

```mermaid
flowchart LR
    accTitle: 思考参数的三层控制边界
    accDescr: 单次请求中与思考相关的配置分为思考开关、强度控制以及输出与状态边界三个层次。
    A["1. 思考开关：是否开启或强制开启"] --> B["2. 强度控制：离散档位或 Token 预算"]
    B --> C["3. 输出与状态边界：输出上限、摘要与跨轮回传"]
```

很多线上问题源自把这三层混为一谈：例如试图用压低 `max_tokens` 来减少思考耗时，或者把某家的 `minimal` 当成完全关闭思考。看清三层边界，再对照各家参数表会清晰得多。

## 七家主流 API 思考强度参数总览

下表汇总七家接口在核心文本对话端点上的思考控制字段与边界。

| 供应商 / 平台 | 核心控制字段 | 控制范式 | 常见强度取值 | 默认状态 | 关闭思考方式 |
| --- | --- | --- | --- | --- | --- |
| [OpenAI](https://developers.openai.com/api/docs/guides/reasoning) | Responses：`reasoning.effort`；Chat Completions：`reasoning_effort` | 离散档位（可叠加 `reasoning.mode`） | `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max`（依模型与端点） | 多数模型默认 `medium` | 传 `none`（仅部分模型支持，不支持返回 400） |
| [Anthropic Claude](https://platform.claude.com/docs/en/build-with-claude/effort) | `thinking.type` + `output_config.effort`；旧版：`thinking.budget_tokens` | 自适应 + 离散档位（旧模型支持手动预算） | `low`、`medium`、`high`、`xhigh`、`max`（依模型） | 新一代主力多默认 `medium`，其余多默认 `high` | `thinking: {"type": "disabled"}`（始终思考模型返回 400） |
| [Google Gemini](https://aistudio.google.com/docs/thinking) | Interactions：`generation_config.thinking_level`；`generateContent`：`thinkingConfig.thinkingLevel` | 离散档位（Gemini 2.5 旧版为 `thinkingBudget`） | `minimal`、`low`、`medium`、`high`、`xhigh`（依模型） | 旗舰多默认 `high`，轻量系列默认 `medium` 或 `minimal` | Gemini 3/4 无严格关闭开关，支持 `minimal` 的机型接近关闭；2.5 部分机型可用 `thinkingBudget: 0` |
| [DeepSeek](https://api-docs.deepseek.com/guides/thinking_mode/) | OpenAI：`thinking` + `reasoning_effort`；Anthropic：`thinking` + `output_config.effort`；Responses：`reasoning.effort` | 开关 + 离散档位 | 底层归并为 `low`、`high`、`max`（兼容映射其他常见值） | 默认开启，`high` | `thinking.type: "disabled"`，或 Responses 下 `reasoning.effort: "none"` |
| [阿里云百炼（通义千问）](https://help.aliyun.com/zh/model-studio/deep-thinking) | `enable_thinking` + `thinking_budget`（少数模型用 `reasoning_effort`） | 布尔开关 + Token 硬上限 | `thinking_budget` 为正整数（受模型上限约束） | Qwen4 / 3.5+ 混合模型多默认开启；旧 Qwen3 快照多默认关闭 | `enable_thinking: false`（仅混合思考模型支持） |
| [火山方舟（豆包）](https://docs.volcengine.com/docs/ark/deep-thinking?lang=zh) | Chat：`thinking` + `reasoning_effort`；Responses：`thinking` + `reasoning.effort`；Messages：`output_config.effort` | 开关 + 离散档位 | `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max`、`ultra`（按模型映射） | Seed 2.1/2.2 多默认开启且 `high`，Seed 2.0 多默认 `medium` | `thinking.type: "disabled"`，或按模型传 `none` / `minimal` |
| [智谱 BigModel（GLM）](https://docs.bigmodel.cn/cn/guide/capabilities/thinking) | `thinking.type` + `reasoning_effort`；跨轮：`thinking.clear_thinking` | 开关 + 离散档位 | GLM-5.4/5.3 标准 API 仅限 `low`、`high`、`max`；GLM-5.2 支持 `none`~`max` 映射 | 默认开启，`max` | `thinking.type: "disabled"`（仅 GLM-5.2 及更早可关模型支持；5.4/5.3 传值报错） |

## 逐家拆解：参数设计与易错细节

### OpenAI：档位随模型与端点分化，支持正交的 `mode`

OpenAI 在 Responses API 中把推理配置集中在 `reasoning` 对象下，Chat Completions 则保留顶层的 `reasoning_effort`。官方建议推理模型优先使用 Responses API，因为部分新模型和高级能力仅在 Responses 侧完整提供。[OpenAI 推理指南](https://developers.openai.com/api/docs/guides/reasoning)

```json
{
  "model": "gpt-6.3-astra",
  "reasoning": {
    "effort": "medium",
    "summary": "auto"
  },
  "max_output_tokens": 32000,
  "input": "分析这段并发队列的锁竞争风险"
}
```

接入 OpenAI 时有四个容易忽略的差异：

- **同一模型在不同端点的档位范围可能不同。** 例如 `gpt-6.3-astra` 在 Responses API 接受 `low`、`medium`、`high`、`xhigh`、`max`，在 Chat Completions 中传入 `max` 会返回 HTTP 400（`unsupported_value`），需改用 `xhigh`。
- **关闭思考（`none`）和 `minimal` 都有严格的模型白名单。** 例如 `gpt-6-astra`、`gpt-6.2-astra`、`gpt-6.2-sol` 传入 `none` 直接报 400；`gpt-5.4` 拒绝 `minimal`。
- **`reasoning.mode` 与 `reasoning.effort` 正交。** 在支持 `pro` 模式的 GPT-5.6 和 GPT-6 系列模型上，`reasoning.mode: "pro"` 负责切换计算模式，`reasoning.effort` 仍在所选模式内部控制思考深度。
- **采样参数约束严格。** 例如在 `gpt-5.4` 上携带 `temperature` 或 `top_p` 会直接返回 HTTP 400，Responses API 中即使把 `top_p` 设为 `1` 也可能报错。

在较新的 GPT-6 系列模型上，OpenAI 还在 Responses API 引入了 `configuration_update` 输入项，允许在多轮对话中途插入一条配置更新来升降 `reasoning.effort`，同时保持请求级 `reasoning.effort` 不变，从而避免破坏早期的 Prompt Caching 前缀。

### Anthropic Claude：`effort` 作用于全部输出，旧预算参数已退场

Anthropic 在 Claude 4.7 及后续模型中全面切换到[自适应思考（Adaptive Thinking）](https://platform.claude.com/docs/en/build-with-claude/thinking/adaptive)与 [Effort 参数](https://platform.claude.com/docs/en/build-with-claude/effort)的组合。

```json
{
  "model": "claude-opus-5-6",
  "max_tokens": 32000,
  "thinking": {
    "type": "adaptive",
    "display": "summarized"
  },
  "output_config": {
    "effort": "medium"
  },
  "messages": [
    { "role": "user", "content": "评估这次表结构迁移的回滚方案" }
  ]
}
```

Anthropic 的设计有三个鲜明特征：

- **`output_config.effort` 覆盖全部输出 Token，且不要求开启思考。** 它是一个面向整轮回答的行为信号，同时影响推理深度、正文详略程度与工具调用次数（低档位倾向合并操作、减少工具调用次数与前置说明）。在自适应模式下，任何档位都不强制要求产出 thinking block，简单问题依然可能跳过思考。
- **旧版 `budget_tokens` 在新模型上直接报错。** 早期[扩展思考（Extended Thinking）](https://platform.claude.com/docs/en/build-with-claude/extended-thinking)使用 `thinking: {"type": "enabled", "budget_tokens": 10000}`（最小 `1024` 且必须小于 `max_tokens`），且明确说明 `budget_tokens` 属于目标值，硬上限始终是 `max_tokens`。Claude 4.7 及后续模型已经移除支持，继续发送该组合会收到 HTTP 400。
- **默认档位与关闭策略随模型代际变化。** Claude Opus 5.6/5.5、Sonnet 5.6、Haiku 5.5 默认 `medium`，其余支持 `effort` 的模型默认 `high`。Opus 5.6、Sonnet 5.6、Opus 5.5 等模型始终开启自适应思考，传入 `thinking: {"type": "disabled"}` 在任何 `effort` 下都会返回 400；部分允许关闭的模型（如 Haiku 5.5、Opus 5）在 `xhigh` / `max` 档位下传 `disabled` 同样报 400。

此外，直接修改顶层 `output_config.effort` 可能使前面轮次的 Prompt Cache 失效。在支持 per-message effort 的模型与平台上，可以通过消息流里的单轮配置切换档位，同时保住前缀缓存。

### Google Gemini：两套接口并存，`thinkingLevel` 取代 `thinkingBudget`

Google 当前主推 **Interactions API**，同时继续维护存量的 **`generateContent` API**。两套接口的字段位置与响应结构各有约定。[Gemini Thinking 文档](https://aistudio.google.com/docs/thinking)

Interactions API 将思考档位与摘要开关放在 `generation_config` 中，并把思考作为独立的一等 `thought` step 呈现：

```json
{
  "model": "gemini-helium",
  "input": "审计这段重试队列代码是否存在竞态条件",
  "generation_config": {
    "thinking_level": "high",
    "thinking_summaries": "auto"
  }
}
```

而在 `generateContent` API 中，对应配置位于 `thinkingConfig`（Python SDK 中为 `thinking_config`），思考摘要通过 `includeThoughts: true` 开启：

```json
{
  "contents": [{ "role": "user", "parts": [{ "text": "解释事件循环的微任务调度" }] }],
  "generationConfig": {
    "thinkingConfig": {
      "thinkingLevel": "medium",
      "includeThoughts": true
    }
  }
}
```

迁移和适配 Gemini 时需要关注三点：

- **新旧参数互斥。** Gemini 2.5 系列使用整数 `thinkingBudget`（如 `2.5 Flash Lite` 支持 `512`~`24576`，`0` 为关闭，`-1` 为动态思考）。到了 Gemini 3 与 Gemini 4 系列，`thinkingBudget` 已弃用：单独传入会映射为相近的 `thinkingLevel` 并给出警告，与 `thinkingLevel` 同时传入则直接返回 `400` 错误。
- **各型号的档位集合差异很大。** 例如 `gemini-helium` 完整支持 `minimal`、`low`、`medium`、`high`、`xhigh` 五档；`gemini-4-neon` 与 `gemini-4-hydrogen` 支持 `low`~`xhigh`（不支持 `minimal`）；`gemini-4-carbon` 支持 `low`~`high`（默认 `medium`）；`gemini-3-pro-preview` 仅支持 `low` 与 `high`。
- **`minimal` 属于“极简思考”，与严格关闭存在区别。** 它能大幅压缩时延与思考 Token，但在少数需要推演的提示词上仍可能出现极短的内部思考。

### DeepSeek：一套底层三档，适配三种外部协议

[DeepSeek Thinking Mode 文档](https://api-docs.deepseek.com/guides/thinking_mode/)同时兼容 OpenAI Chat Completions、Anthropic Messages 与 Responses 三种协议，但三套协议的开关与档位入口并不一致，解析表格时尤其容易看混：

| 控制项 | OpenAI 格式（Chat Completions） | Anthropic 格式（Messages） | Responses 格式 |
| --- | --- | --- | --- |
| 开关思考 | `{"thinking": {"type": "enabled" / "disabled"}}` | `{"thinking": {"type": "enabled" / "disabled"}}` | `{"reasoning": {"effort": "none" / "low" / "high" / "max"}}`（`none` 关闭） |
| 强度调节 | `{"reasoning_effort": "low" / "high" / "max"}` | `{"output_config": {"effort": "low" / "high" / "max"}}` | 与上行共用 `reasoning.effort` |

DeepSeek 的工程特点非常鲜明：

- **宽容的档位归并策略。** 模型底层实际只有 `low`、`high`、`max` 三档（默认开启且为 `high`），但接口层对常见跨厂商档位做了自动映射：`minimal` 映射为 `low`，`medium` 与 `xhigh` 映射为 `high`，`ultra` 映射为 `max`。这种策略降低了客户端迁移报错率，但业务方需要知道设 `medium` 实际走的是 `high`。
- **OpenAI SDK 传参位置。** 使用 OpenAI Python SDK 时，`reasoning_effort` 可直接作为顶层关键字参数，`thinking` 需放在 `extra_body` 中。
- **采样参数静默失效。** 思考模式下不支持 `temperature`、`presence_penalty` 和 `frequency_penalty`；为兼容现有客户端，传入这些字段不会报错，但完全不起作用。`top_p` 的生效规则也随具体模型（如 `deepseek-flash` 与 `deepseek-v4-pro`）而异。

### 阿里云百炼（通义千问 Qwen）：布尔开关配 Token 硬截断

在主流大厂中，[阿里云百炼的深度思考接口](https://help.aliyun.com/zh/model-studio/deep-thinking)是少数仍以布尔开关 `enable_thinking` 加整数预算 `thinking_budget` 为主线的方案。

```json
{
  "model": "qwen4-max",
  "messages": [
    { "role": "user", "content": "比较 RocketMQ 与 Kafka 在电商事务消息中的取舍" }
  ],
  "stream": true,
  "stream_options": { "include_usage": true },
  "enable_thinking": true,
  "thinking_budget": 8192
}
```

百炼接口有几项值得留意的工程细节：

- **`thinking_budget` 是硬截断上限。** 一旦思考过程生成的 Token 达到 `thinking_budget`，模型立即停止思考并转入最终回答。这与 Anthropic 旧版“只作为目标提示”的 `budget_tokens` 在行为上明显不同，因此可以把 `thinking_budget` 当作成本与首字延迟的直接阀门，同时要注意值过小会让推理戛然而止。
- **SDK 传参位置随语言而变。** OpenAI 兼容端点下，Python 和 Java SDK 需把 `enable_thinking`、`thinking_budget`、`preserve_thinking` 放进 `extra_body`；Node.js SDK 和原始 HTTP 请求直接放在顶层；DashScope 原生 HTTP 则放在 `parameters` 对象内。
- **多模型平台内的参数差异。** 百炼同时托管 Qwen 与第三方模型：部分开源版深度思考模型（如 `qwen3.5-122b-a10b`、`qwen3.5-27b`）开启思考时仅支持流式调用，非流式会报 `parameter.enable_thinking only support stream call`；部分特定模型（如 `qwen3.8-omni-flash` 或百炼托管的 `glm-5.4`、`MiniMax-M4`）改为通过 `reasoning_effort` 调节思考深度。

### 火山方舟（豆包 Doubao）：三协议齐备，映射规则按型号细化

[火山方舟深度思考文档](https://docs.volcengine.com/docs/ark/deep-thinking?lang=zh)同时提供 Chat API、Responses API 与兼容 Anthropic 的 Messages API，分别用 `reasoning_effort`、`reasoning.effort` 和 `output_config.effort` 调节思维链长度，并配套 `thinking: {"type": "enabled" | "disabled"}` 开关。

```json
{
  "model": "doubao-seed-2-2-turbo-261215",
  "messages": [
    { "role": "user", "content": "总结这份压测报告中的长尾瓶颈" }
  ],
  "thinking": { "type": "enabled" },
  "reasoning_effort": "low",
  "max_completion_tokens": 16384
}
```

接入火山方舟时有两个容易踩坑的点：

- **同一平台下不同型号的默认档位和映射表差异很大。** 例如 `doubao-seed-2-2-turbo` 默认 `high`，传 `minimal` 关闭思考、传 `medium` 映射为 `high`、传 `xhigh`/`ultra` 映射为 `max`；而 `doubao-seed-2-0` 系列默认 `medium`，传 `none` 映射为 `minimal`（关闭思考），传 `xhigh`/`max`/`ultra` 映射为 `high`。其中 `ultra` 仅在 Chat API 和 Messages API 可用。
- **长思考下的超时治理。** 官方文档专门提醒深度思考耗时长，优先使用流式输出保活连接；非流式调用建议把超时拉大到 30 分钟以上，并注意链路上的 TCP Keep-Alive，避免客户端断连却照常计费。

### 智谱 BigModel（GLM）：强制思考演进与端点校验差异

[智谱深度思考文档](https://docs.bigmodel.cn/cn/guide/capabilities/thinking)与[思考模式文档](https://docs.bigmodel.cn/cn/guide/capabilities/thinking-mode)把开关与跨轮缓存策略放进 `thinking` 对象，把强度档位 `reasoning_effort` 放在请求顶层（`GLM-5.2` 及以上支持）。

```json
{
  "model": "glm-5.4",
  "messages": [
    { "role": "user", "content": "排查这段 Go 代码的 goroutine 泄漏" }
  ],
  "thinking": {
    "type": "enabled",
    "clear_thinking": false
  },
  "reasoning_effort": "high"
}
```

智谱接口有三个特别值得注意的边界：

- **新一代主力模型转为强制思考。** `GLM-5.4`、`GLM-5.3`、`GLM-5.3-FLASH` 已取消关闭选项，传入 `thinking.type: "disabled"` 直接返回参数错误。对延迟敏感的场景需要改为设置 `reasoning_effort: "low"`。
- **标准 API 与 Coding Plan 端点的校验宽容度不同。** 在标准 API 中，`GLM-5.4` / `GLM-5.3` 系列仅接受 `low`、`high`、`max` 三个值，传入 `medium` 或 `none` 会直接报错；在 Coding Plan 端点上，`none`/`minimal`/`low` 会自动归并为 `low`，`medium`/`high` 归并为 `high`，`xhigh`/`max` 归并为 `max`。`GLM-5.2` 则在两种端点都接受七档输入并按规则映射。
- **保留式思考（Preserved Thinking）通过 `clear_thinking` 显式控制。** 设为 `false` 时，模型会复用历史轮次的 `reasoning_content`；标准 API 从 `GLM-5.4` 起默认即为 `false`，更早模型默认 `true`。

## 五个最容易引发线上故障的共性维度

把七家接口放在一起对照，真正在生产环境引发故障的往往集中在下面五个边界。

### 1. 输出上限与思考 Token 共享额度

OpenAI（`max_output_tokens` / `max_completion_tokens`）、Anthropic（`max_tokens`）、Gemini（`max_output_tokens`）、火山方舟（`max_completion_tokens` / `max_output_tokens`）和智谱（`max_tokens`）中，**思考过程产生的 Token 与最终回复共享同一个输出上限，且思考 Token 同样按输出计费**（即使只返回摘要或完全不返回思考文本，底层生成的完整思考 Token 仍计入用量与账单）。

当调用方开启 `high` / `xhigh` / `max`，却沿用非推理模型时代的 `max_tokens: 1024` 或 `2048` 时，模型可能在思考阶段就把额度用完，最终回复为空字符串，或导致工具调用的 JSON 参数被截断：

- OpenAI Responses 返回 `status: "incomplete"`，且 `incomplete_details.reason == "max_output_tokens"`；
- Gemini Interactions 返回 `status: "incomplete"`，`generateContent` 返回 `finish_reason: MAX_TOKENS`；
- 已经消耗的思考 Token 仍然正常计费。

**工程建议**：控制成本与延迟的手段是调低强度档位（或在百炼使用 `thinking_budget`），压低 `max_tokens` 只会制造截断故障。高强度档位下应显著放宽总输出上限（例如 OpenAI 文档建议起步预留至少 `25,000` Token，Anthropic 对 `xhigh`/`max` 建议从 `64,000` 起步）并开启流式输出。

### 2. 关闭思考的三类语义：可关、近似关闭与强制思考

不同模型对“不要思考”的响应分为三种：

| 行为类型 | 代表模型 | 传关闭参数的后果 |
| --- | --- | --- |
| 支持显式关闭 | DeepSeek、百炼混合思考 Qwen、方舟多数豆包、GLM-5.2、部分 Claude 模型 | 跳过思考过程，无推理 Token 消耗 |
| 极简档位近似关闭 | Gemini 3/4 支持 `minimal` 的模型 | 极低推理开销，仍保留少量触发可能 |
| 强制思考 | Claude Opus/Sonnet 5.6、OpenAI GPT-6 Astra / 6.2、GLM-5.4 / 5.3、百炼仅思考模型 | 传 `disabled` 或 `none` 直接返回 HTTP 400 |

如果多模型网关把用户的“关闭思考”硬编码翻译为 `thinking.type: "disabled"` 或 `reasoning_effort: "none"`，一旦路由切换到强制思考模型，整条链路就会立刻报 400。网关必须区分“严格禁止思考（不满足则拒绝路由）”与“尽量降低思考（自动降级到该模型最低档位）”。

### 3. 多轮对话与工具调用中的思考状态回传

单轮问答不需要关心思考内容怎么回传；一旦进入多轮 Agent 或连续工具调用，各家的回传要求差异极大，漏传轻则效果退化，重则直接触发 400：

| 供应商 / 平台 | 思考内容返回形式 | 多轮 / 工具调用回传要求 |
| --- | --- | --- |
| OpenAI Responses | 摘要 `summary` + 加密 `encrypted_content`（`store: false` 默认返回） | 工具调用循环需带回对应 reasoning item；跨轮可用 `previous_response_id` 或原样回传完整输出项（支持 `reasoning.context: "all_turns"` 的同族模型可跨轮复用；篡改前缀会触发 `prefix_mismatch` 丢弃） |
| Anthropic Messages | 签名 `thinking` block（配合 `display` 控制展示） | 工具调用循环中须将带签名的 `thinking` block 原样回传 |
| Google Gemini | `thought` step（Interactions）或 part 附着 `thoughtSignature`（`generateContent`） | 有状态模式用 `previous_interaction_id` 自动托管；无状态模式下必须原样回传全部 `thought` 块或签名，工具调用漏传会返回 4xx |
| DeepSeek | 明文 `reasoning_content` | 未传 `tools` 时无需回传（传了也忽略）；**携带 `tools` 的请求必须完整回传此前每轮的 `reasoning_content`（包括未触发工具的轮次），缺失返回 HTTP 400** |
| 阿里云百炼 | 明文 `reasoning_content` | 默认不拼接历史思考；需要模型参考前轮推理时显式传 `preserve_thinking: true` 并附带历史 `reasoning_content`（计入输入 Token） |
| 火山方舟 | 部分模型返回摘要 `reasoning_content` + 加密原文 `encrypted_content`；部分直接返回原文 | 启用摘要的模型在多轮工具调用中须原样回传 `encrypted_content`（优先于摘要，仅回传摘要会导致推理效果下降）；Responses 推荐 `previous_response_id` |
| 智谱 BigModel | 明文 `reasoning_content` | 交错思考 + 工具调用须原样回传；跨轮开启保留式思考（`clear_thinking: false`）时须完整、未修改、按原顺序透传历史 `reasoning_content` |

与前一篇 [大模型API的协议转换实践](/posts/llm-protocol-conversion/) 中的结论一致：**加密推理项与签名强绑定来源供应商和模型族**。同一会话中途切换供应商，或跨模型族降级时，应主动剥离上游加密推理块与签名，只保留可见消息、工具调用和工具结果，防止目标端验签失败或直接拒收。

### 4. 采样参数、流式与工具调用的联动约束

开启思考后，很多常规推理参数的行为会发生变化：

- **采样参数**：OpenAI 部分推理模型拒绝 `temperature` / `top_p`（报 400）；DeepSeek 静默忽略 `temperature`、`presence_penalty`、`frequency_penalty`；智谱 GLM 则仍支持 `temperature` / `top_p`（并提供 `do_sample` 开关）。
- **流式强制要求**：百炼部分开源思考模型非流式调用直接报错；Anthropic、火山方舟等虽支持非流式，但在高档位长思考下极易撞上网关或 HTTP 代理超时。
- **工具调用与结构化输出**：Anthropic 在强制工具调用（`tool_choice`）下会跳过前置思考，旧版扩展思考甚至直接拒绝强制工具调用；百炼部分模型在使用结构化输出时要求关闭思考。

### 5. 会话中途调档与 Prompt Cache 的权衡

长会话 Agent 常见这样的诉求：开头读文件、列计划用 `high`，中间机械式批量修改降到 `low`，最后架构审校再拉回 `high`。

在多数接口中，直接改动请求顶层的思考参数（例如顶层 `output_config.effort` 或旧版 `budget_tokens`）会改变服务端渲染出的系统提示前缀，导致此前积累的 Prompt Cache 失效，输入成本和首字延迟反而飙升。

2026 年的新接口开始针对这个问题给出原生解法：OpenAI Responses 提供了 `configuration_update` 输入项，Anthropic 在支持模型上提供了 per-message effort，两者都通过把档位变更追加在消息流尾部，在不改动前文前缀的前提下切换后续轮次的思考强度。如果当前使用的模型尚不支持这类增量调档，又高度依赖长对话缓存，稳妥做法是在会话启动时选定固定档位，或者把轻量高频子任务拆给独立的低档位子调用。

## 多模型网关的统一抽象与适配建议

如果业务同时接入多家大模型，把各家的 `if model == ...` 散落在业务代码里很快就会失控。更可维护的方式是在网关层建立**统一思考意图 + 模型能力注册表 + 协议翻译器**三层结构：

```mermaid
flowchart TD
    accTitle: 多模型网关思考强度适配流程
    accDescr: 网关接收统一思考档位后，按供应商、端点和模型查询能力注册表，执行原生映射或按策略降级，补齐输出上限与超时并记录观测指标。
    A["业务请求：off / low / medium / high / max"] --> B["按 Provider + Endpoint + Model 查能力注册表"]
    B --> C{"目标模型是否支持该档位"}
    C -->|支持| D["映射为原生参数并清理冲突采样字段"]
    C -->|不支持关闭或缺少档位| E{"降级策略"}
    E -->|strict| F["显式返回 4xx 能力不支持"]
    E -->|fallback| G["对齐到最近合法档位并记录 effective_effort"]
    D --> H["补足输出上限与超时配置"]
    G --> H
    H --> I["发送上游请求并采集观测指标"]
```

### 第一步：按“供应商 + 端点 + 模型”维护能力元数据

思考参数的约束粒度已经细到**具体模型和具体端点**（例如同一模型在 Chat Completions 与 Responses 可选档位不同，或在标准 API 与 Coding Plan 端点的校验规则不同）。能力注册表至少应声明以下字段：

```json
{
  "provider": "zhipu",
  "endpoint": "chat_completions",
  "model": "glm-5.4",
  "thinking_protocol": "toggle_plus_effort",
  "mandatory_thinking": true,
  "supported_efforts": ["low", "high", "max"],
  "default_effort": "max",
  "effort_mapping": {
    "low": "low",
    "medium": "high",
    "high": "high",
    "max": "max"
  },
  "strip_sampling_params": [],
  "require_streaming": false,
  "recommended_min_max_tokens": 16384,
  "state_passback": {
    "field": "reasoning_content",
    "preserve_param": "thinking.clear_thinking=false",
    "required_on_tools": true
  }
}
```

有了这份声明，参数适配、冲突字段清理（如为 OpenAI 特定模型剥离 `temperature`/`top_p`）、最小 `max_tokens` 保护以及超时兜底都可以数据驱动完成。

### 第二步：明确统一档位的近似映射边界

跨厂商的 `low` / `medium` / `high` / `max` 表达的是“同一模型内部的相对投入梯度”，各家之间不存在绝对的 Token 等价关系。网关面向业务方提供一个紧凑的五档抽象（`off`、`low`、`medium`、`high`、`max`）通常足够，参考映射策略如下：

| 统一档位 | OpenAI | Anthropic | Gemini 3/4 | DeepSeek | 阿里云百炼（Qwen） | 火山方舟（豆包） | 智谱 GLM（5.4） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `off` | `none`（不支持时走策略） | `thinking: disabled`（不支持时走策略） | `minimal`（近似）或走策略 | `disabled` / `none` | `enable_thinking: false` | `thinking: disabled` | 强制思考，走策略降 `low` 或拒绝 |
| `low` | `low` | `effort: low` | `low` | `low` | `true` + 较小 `thinking_budget` | `low` | `low` |
| `medium` | `medium` | `effort: medium` | `medium` | `high`（无原生中档） | `true` + 中等 `thinking_budget` | `medium`（按型号映射） | `high`（无原生中档） |
| `high` | `high` | `effort: high` | `high` | `high` | `true` + 较大 `thinking_budget` | `high` | `high` |
| `max` | `xhigh` / `max`（依端点） | `xhigh` / `max` | `xhigh` / `high` | `max` | `true` + 不设限或高预算 | `max` | `max` |

上表刻意标出了“无原生中档”和“强制思考”的落差。实际实现时，网关应在响应头或内部日志中同时记录 `requested_effort` 与实际下发的 `effective_effort`，让调用方清楚请求是否发生了近似映射或降级。

### 第三步：用实测和观测替代拍脑袋调参

OpenAI、Anthropic 和 Google 在官方文档中都不约而同地给出了同一条建议：**升级模型版本后，不要直接沿用上一代模型的档位配置。** 同一个 `medium` 或 `high` 在不同代际模型上的思考长度、默认基准和性价比拐点经常发生偏移。

上线前后建议固定采集五项指标，并按任务类型（分类抽取、常规问答、代码生成、多步工具 Agent）分桶做档位扫频：

| 观测维度 | 关注重点 |
| --- | --- |
| 思考 Token 占比 | `reasoning_tokens` / `thinking_tokens` 占总输出的比例，定位简单请求过度思考 |
| 首字延迟（TTFT）与总耗时 | 区分“思考等待耗时”与“正文输出速率”，避免把长思考误判为网络或推理节点变慢 |
| 上限截断率 | 统计 `incomplete` / `MAX_TOKENS` 比例，及时发现输出上限预留不足 |
| 缓存命中率 | 监控中途切换档位或历史思考回传格式变动后的缓存命中波动 |
| 任务通过率与工具错误率 | 在固定评测集上对比相邻档位的质量增益，优先选用满足质量底线的最低档位 |

各家大模型 API 在思考强度控制上正在走向同一个方向：由模型自适应决定何时思考、思考多深，由调用方通过离散档位表达质量、时延与成本的偏好。真正决定多模型接入稳定性的，在于把关闭权限、端点校验差异、输出上限共享以及多轮推理状态回传这些边界显式建模，并用真实业务评测校准每个模型的档位落点。
