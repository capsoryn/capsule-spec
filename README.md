# Agent Capsule Specification

An open format for **portable AI agent state**: a task, a provider-neutral transcript, structured memory, a git workspace and a hash-chained event log, all in one directory. Any conforming runtime can resume it on any machine, with any model.

- [SPEC.md](SPEC.md): the v0.1 draft
- [SPEC.zh.md](SPEC.zh.md): 中文译本. The English text is the one that counts
- [schemas/](schemas/): JSON Schemas (2020-12) for manifest, task, message, event and checkpoint
- [examples/add-feature/](examples/add-feature/): a capsule produced by a real run (scripted model, Docker sandbox)
- [check.py](check.py): a standalone conformance checker that needs only `jsonschema`

```bash
pip install jsonschema
python check.py examples/add-feature --allow-missing-git
```

(Examples ship without `workspace.git/`, because this repository can't contain another one. Real capsules must have it.)

**Related work.** [Letta Agent File (.af)](https://github.com/letta-ai/agent-file) covers agent config and memory. LangGraph checkpointers and OpenHands event streams are tied to their frameworks. The IETF individual draft [draft-schemacommons-aaif](https://datatracker.ietf.org/doc/draft-schemacommons-aaif/) proposes agent-state checkpoints and migration. This spec adds three things: the workspace, a tamper-evident log, and model-independent continuation in one bundle.

License: Apache-2.0
