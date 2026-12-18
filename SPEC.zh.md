# 智能体胶囊规范 — v0.1（草案）

状态：**草案**。1.0 之前允许不兼容的改动。

本文是[英文规范](https://github.com/capsoryn/capsule-spec/blob/main/SPEC.md)的中文译本。两者不一致时，以英文版为准。

**智能体胶囊**（Agent Capsule）是 AI 智能体工作的一份自包含、可迁移的记录：它的任务、不依赖厂商的对话、结构化记忆、文件工作区，以及一份记录其所有行为、改动即可察觉的日志。任何符合规范的运行时都可以在任何机器上、用任何模型恢复一个胶囊。

关键词“必须”（MUST）、“不得”（MUST NOT）、“应当”（SHOULD）和“可以”（MAY）的含义与 RFC 2119 相同。

---

## 1. 目录结构

胶囊是一个目录。导出时成为单个 `.capsule` 文件（见第 9 节）。

```
<capsule>/
  manifest.json          必需  身份、状态、当前检查点、运行要求
  task.json              必需  智能体要做什么，以及如何检查成功
  events.jsonl           必需  只追加、以哈希相连的事件日志（第 6 节）
  state/
    transcript.jsonl     必需  不依赖厂商的消息（第 5 节）
    memory.json          可选  结构化、不依赖模型的工作记忆
    summary.md           可选  较早对话的滚动摘要
  checkpoints/           可选  每个检查点一个 JSON 文件（第 7 节）
  workspace/             必需  智能体的文件（第 8 节）
  workspace.git/         必需  workspace/ 的 git 仓库，存放在它之外（第 8 节）
  receipts/
    anchors.json         可选  事件根哈希的链上锚定（第 10 节）
```

除了凭据（第 4 节）和清单中指定的沙箱镜像，运行时**不得**要求胶囊目录之外的任何文件才能恢复它。

## 2. `manifest.json`

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `spec_version` | string | ✓ | 本文档对应 `"0.1"` |
| `capsule_id` | string | ✓ | 32 个小写十六进制字符，随机生成，永不重复使用 |
| `name` | string | ✓ | 供人阅读的名称，`[a-z0-9][a-z0-9-_.]{0,63}` |
| `created_at` | string | ✓ | RFC 3339 UTC 时间戳 |
| `updated_at` | string | ✓ | RFC 3339 UTC 时间戳 |
| `status` | enum | ✓ | `created`、`running`、`paused`、`completed`、`failed` |
| `model` | string | ✓ | 当前指定的模型（由运行时定义的 id，例如 `anthropic/claude-sonnet-5-5`） |
| `head` | string\|null | ✓ | 最新检查点的 id，或 null |
| `parent` | object\|null |  | 用于分叉：它从哪里分出，`{capsule_id, checkpoint}` |
| `sandbox` | object | ✓ | `{image, network}`；`network` 为 `"none"` 或允许的主机列表 |
| `credentials_required` | string[] |  | 需要其密钥的厂商名称，例如 `["anthropic"]`，只列名称 |
| `runtime` | object |  | 最后写入该胶囊的运行时，`{name, version}` |

## 3. `task.json`

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `goal` | string | ✓ | 用自然语言描述的任务 |
| `acceptance` | object |  | `{command, timeout_s}`：在沙箱内退出码为 0 表示成功 |
| `constraints` | string[] |  | 给模型的额外规则 |
| `budget` | object |  | `max_steps`、`max_tokens`、`max_usd`、`max_wall_s` 中的任意几项 |

## 4. 机密信息

胶囊**不得**包含凭据。运行时把密钥保存在自己的凭据存储中，运行时再注入。导出之前，运行时**必须**扫描胶囊中的凭据特征，一旦匹配就**必须**拒绝导出。

## 5. 对话（`state/transcript.jsonl`）

每行一个 JSON 对象，按顺序排列。消息不依赖厂商，所以任何模型都能接着进行：

```json
{"role":"system|user|assistant|tool",
 "content":[{"type":"text","text":"..."}],
 "tool_calls":[{"id":"call_1","name":"write_file","arguments":{"path":"a.py","content":"..."}}],
 "tool_call_id":"call_1",
 "model":"anthropic/claude-sonnet-5-5",
 "ts":"2026-12-17T10:00:00Z"}
```

- `tool_calls` 只出现在 `assistant` 消息中。`arguments` 是 JSON **对象**，绝不是字符串。
- `tool_call_id` 只出现在 `tool` 消息中。
- `model` 记录某条 `assistant` 消息由哪个模型产生（更换模型后很有用）。
- 继续运行时**不得**依赖厂商特有的字段（推理签名、缓存提示）。运行时**可以**把它们保存在 `"ext"` 下。

### 5.1 适应较小的上下文窗口

对话本身从不缩短。如果当前模型放不下，运行时会改为发送一份**视图**。视图保留前两条消息（系统提示和任务），把中间一段换成一条概括它的 `user` 消息，并保留放得下的最近消息。视图的最近部分绝不会以一条对应调用已被截掉的 `tool` 消息开头。摘要保存在 `state/summary.md`；当被压缩的范围变化时，会记录一个 `compact` 事件。

## 6. 事件日志（`events.jsonl`）

每行一个事件：

```json
{"seq":0,"ts":"...","type":"capsule_created","data":{...},"prev_hash":"000…0","hash":"…"}
```

- `seq` 从 0 开始，每次恰好加 1。
- 事件 0 的 `prev_hash` 是 64 个零。其他每个事件的 `prev_hash` 等于前一个事件的 `hash`。
- `hash = sha256_hex( canonical_json({seq, ts, type, data, prev_hash}) )`。
- **规范化 JSON**：UTF-8，对象的键按顺序排列，没有无意义的空白（分隔符为 `,` 和 `:`），非 ASCII 字符原样输出，没有 NaN/Infinity。（等价于 Python 的 `json.dumps(x, sort_keys=True, separators=(",",":"), ensure_ascii=False)`。）
- 运行时**必须**先追加事件，**然后**才能把某个副作用的结果报告给模型。

核心事件类型（运行时**可以**添加自己的类型，以 `x-` 为前缀）：

| 类型 | 数据 |
|---|---|
| `capsule_created` | `{name, model}` |
| `run_started` / `run_ended` | `{model}` / `{status, reason}` |
| `model_call` | `{model, input_tokens, output_tokens, cost_usd, latency_ms, finish}` |
| `tool_call` | `{id, name, arguments}` |
| `tool_result` | `{id, ok, output_sha256, output_preview}` |
| `acceptance` | `{command, exit_code, passed}` |
| `checkpoint` | `{id, workspace_commit, state_sha256, event_root}` |
| `restore` | `{to_checkpoint, dropped_messages}`：用户把胶囊移回某个检查点 |
| `recover` | `{to_checkpoint, dropped_messages, workspace_dirty, previous_status}`：运行时回滚了中途死掉的一步 |
| `model_switch` | `{from, to}` |
| `compact` | `{compacted_messages, max_input_tokens}`：发给模型的是压缩视图（第 5.1 节） |
| `fork` | 父胶囊：`{from_checkpoint, branch, branch_capsule_id, model}`；分支：`{from_capsule, from_checkpoint, from_event_root, model}` |
| `promote` | `{branch, branch_capsule_id, branch_checkpoint, branch_event_root, model}`：采用了某个分支的结果 |
| `migrate` | `{from_host, to_host, export_sha256}`：主机是不透明的标签（例如哈希），绝不是主机名 |
| `anchor` | `{checkpoint, event_root, chain_id, contract, tx_hash, block}`：事件根哈希已发布到链上 |
| `human_input` | `{text}` |
| `error` | `{where, message}` |

## 7. 检查点（`checkpoints/<id>.json`）

```json
{"id":"cp-0001","parent":null,"created_at":"...","model":"...",
 "workspace_commit":"<git sha>","state_sha256":"<sha256 of state/ files>","transcript_len":12,
 "events":{"from":0,"to":17},"event_root":"<merkle root>",
 "usage":{"input_tokens":0,"output_tokens":0,"cost_usd":0}}
```

`transcript_len` 是该检查点时对话的行数；恢复到它时，对话会截断到这个长度。

`events` 是自上一个检查点以来事件 `seq` 的范围，直到（但不包括）本检查点自己的 `checkpoint` 事件；`event_root` 是它们的 Merkle 根（第 10 节）。

**当前检查点**（head）是胶囊当前所处的检查点：最新的 `checkpoint` 事件，或之后某次 `restore` 的目标。恢复从不删除之后的检查点或事件；日志只会增长。

运行时**应当**在智能体的每一步之后保存检查点。启动时，如果工作区或对话与当前检查点不同（某次运行中途死掉），它**必须**先回滚到当前检查点并记录 `recover`，然后才能继续。

`state_sha256` 是一个规范化 JSON 对象的 sha256，该对象把 `state/` 下每个文件的路径（相对路径，以 `/` 分隔）映射到其内容的 sha256 十六进制值。

`state/` 中除对话以外的文件（例如 `summary.md`、`memory.json`）会复制到 `checkpoints/<id>.state/`，这样恢复时能原样还原。

## 7.1 分叉

分叉是一个新胶囊。它的 `manifest.parent` 为 `{capsule_id, checkpoint}`。它的 `workspace.git/` 是父胶囊的副本，工作区重置到该检查点的提交，因此历史是共享的。它的对话是父胶囊的前 `transcript_len` 行。双方的日志都记录一个 `fork` 事件。把某个分支的结果采用到父胶囊，记录为 `promote`。

## 8. 工作区

`workspace/` 存放智能体的文件。它的 git 仓库是与 `workspace/` 同级的 `workspace.git/`（用法为 `git --git-dir=workspace.git --work-tree=workspace`）。每个检查点**必须**是一次提交；检查点记录其 SHA。运行时以固定的作者身份提交，所以提交的 SHA 不依赖主机。

出于安全考虑，仓库存放在 `workspace/` 之外。运行时在每一步之后都会在宿主机上执行 git。如果仓库位于沙箱可写的文件夹内，沙箱中的代码就可能植入钩子或配置项（`core.hooksPath`、`core.fsmonitor`、过滤器驱动），随后由宿主机执行。因此：

- 运行时**不得**让沙箱访问 `workspace.git/`。
- 对于不是自己创建的胶囊，运行时**不得**执行 git 钩子，也**不得**采纳不是自己写入的仓库配置。导入时，它**必须**用自己的最小配置替换 `workspace.git/config`，并删除 `workspace.git/hooks/`、`info/attributes` 和 `objects/info/alternates`。
- 出现在 `workspace/` 内的 `.git` 是智能体的普通数据，**不得**用作仓库。

读取方**可以**接受由本规范早期草案写出、把仓库放在 `workspace/.git` 的胶囊，方法是把它移到 `workspace.git/` 并应用上述规则。

## 9. 导出格式

`.capsule` 文件是用 zstd 压缩的 tar 归档，根目录为胶囊目录，外加 `EXPORT.json`：`{spec_version, capsule_id, files: {path: sha256}}`。导入方**必须**验证每个哈希，并且**必须**拒绝主版本未知的 `spec_version`。

## 10. 事件根哈希与锚定

一段事件范围的**事件根哈希**，是对这些事件的 `hash` 值（作为原始 32 字节叶子）计算的 RFC 6962 Merkle 树哈希：
`leaf = sha256(0x00 || h)`，`node = sha256(0x01 || left || right)`，在小于 *n* 的最大的 2 的幂处拆分。只有一个叶子的树，其哈希就是该叶子的哈希。空范围没有根哈希。

锚定会在公共链上发布 `(capsule_id, checkpoint_id, event_root)`。在 EVM 链上，参考合约是 `ReceiptRegistry`（[capsoryn-contracts](https://github.com/capsoryn/capsoryn-contracts)）。它发出 `Anchored(bytes32 indexed capsuleId, bytes32 indexed checkpointId, bytes32 root, address indexed submitter)`，其中：

- `capsuleId` 是 16 个 id 字节，后接 16 个零字节
- `checkpointId` 是 ASCII 形式的 id，右侧补零
- `root` 是原始的 32 字节事件根哈希

任何人都可以锚定任何内容，所以验证方还必须检查 `submitter` 是它信任的对象。锚定列在 `receipts/anchors.json` 中：

```json
[{"checkpoint":"cp-0005","event_root":"…","network":"rh-testnet","chain_id":46630,
  "contract":"0x…","tx_hash":"0x…","block":0,"submitter":"0x…","anchored_at":"…"}]
```

锚定证明日志在锚定所在区块之后没有被改动。它**不**证明智能体的输出是正确的。

## 11. 符合性

满足以下条件的运行时符合 v0.1：(a) 写出的胶囊能通过 `schemas/` 的验证；(b) 生成有效的哈希链；(c) 在获得其模型的凭据或替代模型后，能恢复由其他运行时写出的任何有效的 v0.1 胶囊。
