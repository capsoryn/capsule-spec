# Agent Capsule Specification — v0.1 (draft)

Status: **draft**. Breaking changes are allowed until 1.0.

An **Agent Capsule** is a self-contained, portable record of an AI agent's work: its task, its conversation in a provider-neutral form, its structured memory, its file workspace, and a tamper-evident log of everything it did. Any conforming runtime can resume a capsule, on any machine and with any model.

The key words MUST, SHOULD and MAY are used as in RFC 2119.

---

## 1. Layout

A capsule is a directory. It is exported as a single `.capsule` file (see §9).

```
<capsule>/
  manifest.json          REQUIRED  identity, status, head, requirements
  task.json              REQUIRED  what the agent must do and how success is checked
  events.jsonl           REQUIRED  append-only, hash-chained event log (§6)
  state/
    transcript.jsonl     REQUIRED  provider-neutral messages (§5)
    memory.json          OPTIONAL  structured, model-agnostic working memory
    summary.md           OPTIONAL  rolling compaction of older transcript
  checkpoints/           OPTIONAL  one JSON file per checkpoint (§7)
  workspace/             REQUIRED  the agent's files (§8)
  workspace.git/         REQUIRED  the git repository of workspace/, kept outside it (§8)
  receipts/
    anchors.json         OPTIONAL  on-chain anchors of event roots (§10)
```

A runtime MUST NOT require any file outside the capsule directory to resume it, except credentials (§4) and the sandbox image named in the manifest.

## 2. `manifest.json`

| Field | Type | Req | Meaning |
|---|---|---|---|
| `spec_version` | string | ✓ | `"0.1"` for this document |
| `capsule_id` | string | ✓ | 32 lowercase hex chars, random, never reused |
| `name` | string | ✓ | human label, `[a-z0-9][a-z0-9-_.]{0,63}` |
| `created_at` | string | ✓ | RFC 3339 UTC timestamp |
| `updated_at` | string | ✓ | RFC 3339 UTC timestamp |
| `status` | enum | ✓ | `created`, `running`, `paused`, `completed`, `failed` |
| `model` | string | ✓ | model currently assigned (runtime-specific id, e.g. `anthropic/claude-sonnet-5-5`) |
| `head` | string\|null | ✓ | id of the latest checkpoint, or null |
| `parent` | object\|null |  | for forks: `{capsule_id, checkpoint}` it was forked from |
| `sandbox` | object | ✓ | `{image, network}`; `network` is `"none"` or a list of allowed hosts |
| `credentials_required` | string[] |  | provider names whose keys are needed, e.g. `["anthropic"]` — names only |
| `runtime` | object |  | `{name, version}` of the runtime that last wrote the capsule |

## 3. `task.json`

| Field | Type | Req | Meaning |
|---|---|---|---|
| `goal` | string | ✓ | natural-language task |
| `acceptance` | object |  | `{command, timeout_s}` — exit code 0 inside the sandbox means success |
| `constraints` | string[] |  | extra rules given to the model |
| `budget` | object |  | any of `max_steps`, `max_tokens`, `max_usd`, `max_wall_s` |

## 4. Secrets

A capsule MUST NOT contain credentials. Runtimes keep keys in their own credential store and inject them at run time. Before export, a runtime MUST scan the capsule for credential patterns and MUST refuse to export on a match.

## 5. Transcript (`state/transcript.jsonl`)

One JSON object per line, in order. Messages are provider-neutral, so any model can continue them:

```json
{"role":"system|user|assistant|tool",
 "content":[{"type":"text","text":"..."}],
 "tool_calls":[{"id":"call_1","name":"write_file","arguments":{"path":"a.py","content":"..."}}],
 "tool_call_id":"call_1",
 "model":"anthropic/claude-sonnet-5-5",
 "ts":"2026-12-17T10:00:00Z"}
```

- `tool_calls` appears only on `assistant` messages. `arguments` is a JSON **object**, never a string.
- `tool_call_id` appears only on `tool` messages.
- `model` records which model produced an `assistant` message (useful after switches).
- Provider-specific fields (reasoning signatures, cache hints) MUST NOT be required to continue. A runtime MAY keep them under `"ext"`.

### 5.1 Fitting a smaller context window

The transcript is never shortened. If it doesn't fit the current model, the runtime sends a **view** instead. The view keeps the first two messages (system prompt and task), replaces a middle stretch with one `user` message summarising it, and keeps as many recent messages as fit. The view never begins its recent part with a `tool` message whose call was cut off. The summary is stored in `state/summary.md`, and a `compact` event is logged when the compacted range changes.

## 6. Event log (`events.jsonl`)

One event per line:

```json
{"seq":0,"ts":"...","type":"capsule_created","data":{...},"prev_hash":"000…0","hash":"…"}
```

- `seq` starts at 0 and increases by exactly 1.
- `prev_hash` of event 0 is 64 zeros. For every other event it equals the `hash` of the previous event.
- `hash = sha256_hex( canonical_json({seq, ts, type, data, prev_hash}) )`.
- **Canonical JSON**: UTF-8, object keys sorted, no insignificant whitespace (separators `,` and `:`), non-ASCII emitted as-is, no NaN/Infinity. (Equivalent to Python `json.dumps(x, sort_keys=True, separators=(",",":"), ensure_ascii=False)`.)
- A runtime MUST append an event **before** it reports the result of a side effect to the model.

Core event types (runtimes MAY add their own with an `x-` prefix):

| type | data |
|---|---|
| `capsule_created` | `{name, model}` |
| `run_started` / `run_ended` | `{model}` / `{status, reason}` |
| `model_call` | `{model, input_tokens, output_tokens, cost_usd, latency_ms, finish}` |
| `tool_call` | `{id, name, arguments}` |
| `tool_result` | `{id, ok, output_sha256, output_preview}` |
| `acceptance` | `{command, exit_code, passed}` |
| `checkpoint` | `{id, workspace_commit, state_sha256, event_root}` |
| `restore` | `{to_checkpoint, dropped_messages}`: user moved the capsule back to a checkpoint |
| `recover` | `{to_checkpoint, dropped_messages, workspace_dirty, previous_status}`: runtime rolled back a step that died mid-way |
| `model_switch` | `{from, to}` |
| `compact` | `{compacted_messages, max_input_tokens}`: the model was sent a compacted view (§5.1) |
| `fork` | parent: `{from_checkpoint, branch, branch_capsule_id, model}`; branch: `{from_capsule, from_checkpoint, from_event_root, model}` |
| `promote` | `{branch, branch_capsule_id, branch_checkpoint, branch_event_root, model}`: a branch's result was adopted |
| `migrate` | `{from_host, to_host, export_sha256}`: hosts are opaque labels (e.g. a hash), never hostnames |
| `anchor` | `{checkpoint, event_root, chain_id, contract, tx_hash, block}`: an event root was published on-chain |
| `human_input` | `{text}` |
| `error` | `{where, message}` |

## 7. Checkpoints (`checkpoints/<id>.json`)

```json
{"id":"cp-0001","parent":null,"created_at":"...","model":"...",
 "workspace_commit":"<git sha>","state_sha256":"<sha256 of state/ files>","transcript_len":12,
 "events":{"from":0,"to":17},"event_root":"<merkle root>",
 "usage":{"input_tokens":0,"output_tokens":0,"cost_usd":0}}
```

`transcript_len` is the number of transcript lines at the checkpoint; restoring truncates the transcript to it.

`events` is the range of event `seq`s since the previous checkpoint, up to (not including) this checkpoint's own `checkpoint` event; `event_root` is their Merkle root (§10).

The **head** is the checkpoint the capsule currently stands on: the latest `checkpoint` event, or the target of a later `restore`. Restoring never deletes later checkpoints or events; the log only grows.

A runtime SHOULD checkpoint after every agent step. On start, if the workspace or transcript differs from the head (a run died mid-step), it MUST roll back to the head and log `recover` before continuing.

`state_sha256` is the sha256 of the canonical JSON object mapping each file path under `state/` (relative, `/`-separated) to the sha256 hex of its bytes.

Files in `state/` other than the transcript (e.g. `summary.md`, `memory.json`) are copied to `checkpoints/<id>.state/` so a restore brings them back exactly.

## 7.1 Forks

A fork is a new capsule. Its `manifest.parent` is `{capsule_id, checkpoint}`. Its `workspace.git/` is a copy of the parent's, and its workspace is reset to the checkpoint's commit, so the history is shared. Its transcript is the parent's first `transcript_len` lines. Both logs record a `fork` event. Adopting a branch's result into the parent is recorded as `promote`.

## 8. Workspace

`workspace/` holds the agent's files. Its git repository is `workspace.git/`, a sibling of `workspace/` (used as `git --git-dir=workspace.git --work-tree=workspace`). Each checkpoint MUST be a commit; the checkpoint records its SHA. The runtime commits with a fixed author identity, so commit SHAs do not depend on the host.

The repository is kept out of `workspace/` for safety. The runtime runs git on the host after every step. If the repository were inside the folder the sandbox can write to, code in the sandbox could plant a hook or a config entry (`core.hooksPath`, `core.fsmonitor`, a filter driver) that the host would then execute. Therefore:

- A runtime MUST NOT give the sandbox access to `workspace.git/`.
- A runtime MUST NOT run git hooks, and MUST NOT honour repository config it did not write, for a capsule it did not create. On import it MUST replace `workspace.git/config` with its own minimal config and remove `workspace.git/hooks/`, `info/attributes` and `objects/info/alternates`.
- A `.git` that appears inside `workspace/` is ordinary agent data and MUST NOT be used as the repository.

Readers MAY accept capsules written by drafts of this spec that kept the repository at `workspace/.git`, by moving it to `workspace.git/` and applying the rules above.

## 9. Export format

A `.capsule` file is a tar archive compressed with zstd, holding the capsule directory at its root plus `EXPORT.json`: `{spec_version, capsule_id, files: {path: sha256}}`. Importers MUST verify every hash and MUST refuse unknown major `spec_version`s.

## 10. Event roots and anchors

The **event root** of an event range is the RFC 6962 Merkle tree hash over the events' `hash` values (as raw 32-byte leaves):
`leaf = sha256(0x00 || h)`, `node = sha256(0x01 || left || right)`, splitting at the largest power of two smaller than *n*. A single-leaf tree is its leaf hash. An empty range has no root.

An anchor publishes `(capsule_id, checkpoint_id, event_root)` on a public chain. On EVM chains the reference contract is `ReceiptRegistry` ([capsoryn-contracts](https://github.com/capsoryn/capsoryn-contracts)). It emits `Anchored(bytes32 indexed capsuleId, bytes32 indexed checkpointId, bytes32 root, address indexed submitter)`, where:

- `capsuleId` is the 16 id bytes followed by 16 zero bytes
- `checkpointId` is the ASCII id, zero-padded on the right
- `root` is the raw 32-byte event root

Anyone can anchor anything, so a verifier must also check that the `submitter` is one it trusts. Anchors are listed in `receipts/anchors.json`:

```json
[{"checkpoint":"cp-0005","event_root":"…","network":"rh-testnet","chain_id":46630,
  "contract":"0x…","tx_hash":"0x…","block":0,"submitter":"0x…","anchored_at":"…"}]
```

An anchor proves the log was not changed after the anchoring block. It does **not** prove that the agent's output is correct.

## 11. Conformance

A runtime conforms to v0.1 if it (a) writes capsules that validate against `schemas/`, (b) produces a valid hash chain, (c) can resume any valid v0.1 capsule written by another runtime, given credentials for its model or a substitute model.
