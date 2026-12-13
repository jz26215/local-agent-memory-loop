# local-agent-memory-loop

**A lightweight, zero-vector-DB, plain-Markdown + local Ollama architecture for self-improving AI Agents.**

English · [中文](README.zh-CN.md)

> **Positioning:** An open-source architectural blueprint and runnable minimal MCP skeleton—not a heavy framework. Built for individual developers who want Antigravity, Claude Code, Cursor, or custom agents to grow sharper over time without blowing up cloud token quotas or degrading into spaghetti code.

---

## Why This Exists

Long-term collaboration with cloud coding agents reliably hits four failure modes:

1. **Context Bloat & Pollution**: Even with compaction, long sessions accumulate noise, slow down reasoning, and burn tokens.
2. **Local-Surgery Degradation**: Git records *what* changed, not *why* an unconventional constraint existed. During future iterations, an AI doing a "clean refactor" can accidentally delete a load-bearing workaround and reintroduce old bugs.
3. **Vector-DB Overkill**: Personal agent memory typically has tens to hundreds of high-signal notes. Running a vector database + embedding pipeline adds opacity and ops overhead when plain Markdown files are human-readable and Git-trackable.
4. **Overfitting & Over-Conservatism**: Blindly turning every past mistake into a permanent hard ban turns an agent into a timid box-checker that avoids creative, high-reward approaches.

---

## Architecture (Four-Layer Decoupled Loop)

```text
┌─────────────────────────── Local Machine ───────────────────────────┐
│                                                                     │
│  1. Personal Long-Term Memory (MCP: local-memory)                   │
│     ├── MEMORY.md (<=150-line index + pinned high-signal habits)    │
│     ├── memories/{user, feedback, project, reference}/*.md          │
│     ├── Local Ollama small model (e.g. qwen3.5:4b, zero API cost)   │
│     │     ├─ locate_memory     : pick top 1-3 files from catalog    │
│     │     └─ dream_consolidate : offline audit (dups/conflicts)     │
│     └── Local Git auto-snapshots on every save/delete               │
│                                                                     │
│  2. Project-Level Decisions & Pitfalls (lives in each project repo) │
│     └── <project>/docs/decisions/                                   │
│           ├─ 00-pitfalls.md    (landmines + recurrence + lifecycle) │
│           └─ 01-why-xxx.md     (per-module ADRs: why it is written) │
│                                                                     │
│  3. Isolated Experiment Sandbox (AgentLab/)                         │
│     └── Test bold/risky ideas in isolation before merging to prod   │
│                                                                     │
│  4. Skill Promotion Gate (Human-in-the-Loop -> SKILL.md)            │
│     └── Promote proven patterns with explicit validity preconditions│
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Key Ideas

- **Use a fast non-reasoning local model as a librarian**: A 4B local model (`think: false`, `format: json`) locates exact files from a compact catalog in ~1–2s at zero API cost, while the frontier cloud model reads only the exact ground-truth file(s).
- **Decouple personal memory from project decisions**: User preferences and collaboration corrections (`feedback/`) live in personal memory; codebase-specific *Why* (ADRs) and pitfalls live inside each project's `docs/decisions/`.
- **Lifecycle states + recurrence counters**: Prevent "toxic rule bloat" by tracking `Recurrence` and states (`OPEN` -> `BARRED` -> `ABSORBED` -> `ARCHIVED`).
- **Anti-overfitting guardrails**: Every rule records its **preconditions** (never blind absolute bans), and promoting a pattern to a global `SKILL.md` requires human sign-off.
- **Compliant decision rationales**: Record concise, human-readable decision summaries (*problem -> rejected options -> rationale -> preconditions*)—never dump or store raw hidden chain-of-thought.

---

## Contents

- [`docs/01-two-layer-memory.md`](docs/01-two-layer-memory.md) — Personal 4-category memory vs. project ADRs & pitfalls
- [`docs/02-local-ollama-retrieval-and-dream.md`](docs/02-local-ollama-retrieval-and-dream.md) — Local Ollama retrieval, VRAM `keep_alive` tuning, and Auto Dream
- [`docs/03-skill-evolution-and-anti-overfitting.md`](docs/03-skill-evolution-and-anti-overfitting.md) — Recurrence thresholds, human promotion gates, and exploration vs. exploitation
- [`server/memory_mcp_server.py`](server/memory_mcp_server.py) — Standalone MCP server (requires only `mcp` + Python stdlib)
- [`templates/`](templates) — Ready-to-use `AGENTS.md`, ADR, and pitfalls templates

---

## Quick Start

```bash
pip install mcp
ollama pull qwen3.5:4b
```

Register in your client's `mcp_config.json`:

```json
{
  "mcpServers": {
    "local-memory": {
      "command": "python",
      "args": ["/path/to/local-agent-memory-loop/server/memory_mcp_server.py"],
      "env": {
        "MEMORY_DIR": "/path/to/your/AgentMemory",
        "OLLAMA_URL": "http://127.0.0.1:11434",
        "OLLAMA_MODEL": "qwen3.5:4b"
      }
    }
  }
}
```

Copy `templates/AGENTS.md.example` into your agent's global instructions file (`GEMINI.md`, `CLAUDE.md`, or `.cursorrules`).

---

## License

MIT License.
