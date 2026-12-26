# dsh-shared-memory

[简体中文](README.md) | English

Shared memory across agents and machines — a DeepSeek Harness (DSH) plugin. It connects the shared-memory skill's knowledge base to DSH and supports two sharing modes:

- **Local cross-agent sharing**: DSH / Hermes / opencode / Codex / Antigravity agents on the same machine share one local store (kb.py's default store, or the plugin's configured `root`).
- **Cross-machine team sharing**: the team runs an HTTP server with `kb_server.py`; each agent runs `connect` and shares the same store with read/write tokens. No extra plugin configuration is needed — `kb.py` automatically uses the remote store (a configured `root` forces the local store).

## Features

- **Lightweight**: plain Markdown + git; no embeddings, no background model calls
- **Any content**: experience (pitfall / decision / command), project progress (progress), user preferences (preference), notes (note), and custom types defined as needed
- **Tools**: `kb_search` / `kb_get` / `kb_upsert` tools plus a startup reminder
- **Visual management**: Settings → Memory page: store stats, project graph, entry browser, team-server setup, one-click wiki export; page backend routes go through DSH's host-authenticated `/api` channel and are accessible only to the owner session

## Types

Defaults: `pitfall` / `decision` / `command` / `progress` / `preference` / `note`.

Custom: in the store root's `taxonomy.md`, add `- <name>: <description>` under the `## 类型` section, or run `kb.py types --add <name> --desc "<description>"`.

## Installation

```sh
dsh plugin add dsh-shared-memory
```

Or install from the plugin market (Discover / dshmarket). Refresh the page after installation and check **Settings → Memory**.

> The npm package name `dsh-shared-memory` is exclusive to this project; a same-named third-party repository on GitHub is unrelated.

## Configuration

The plugin row accepts two optional settings (`config` in `cordis.patch.yml`):

```yaml
- insert:
    - id: dsh-shared-memory
      name: dsh-shared-memory
      config:
        root: 'D:\knowledge\_shared-memory'   # store root; omit to use kb.py default (user config or ~/knowledge/_shared-memory)
        python: python                         # Python executable; defaults to python / python3
```

- If `root` is set: the local store is forced (even if a team store is connected).
- If `root` is not set: use `kb.py` resolution — a connected team store uses the remote HTTP store; otherwise the local default store.

## Team store

See the shared-memory skill's README for the server and connection instructions (`kb_server.py` + `kb.py connect`). Local multi-agent and remote team stores can coexist: specify the personal store explicitly with `--local`/`--root`; team stores are used over HTTP by default.

## Tools

| Tool | Purpose |
|---|---|
| `kb_search` | Search active entries by project / text / tags / key / type; returns id, title, key, summary |
| `kb_get` | Read full content by id or key (including bodies of superseded entries) |
| `kb_upsert` | Write from a frontmatter + markdown draft; same project+key replaces the old entry; supports `dry_run` / `no_replace` |

## Requirements

- DSH `>= 0.2.3` (uses host-authenticated Connection Fetch routes)
- Python on the machine (`python` or `python3`)
- A shared-memory store (create one with `kb.py init --examples` from the shared-memory skill; a team store is provided by the server)

## Relationship to the shared-memory skill

This plugin is an optional DSH integration layer for the shared-memory skill: the skill works for any agent, and the plugin only adds DSH tools and automatic reminders. The repository's `skill/` directory bundles the complete skill (`SKILL.md`, `README.md`, `LICENSE`, `scripts/kb.py`, `scripts/kb_server.py`, `scripts/install_agents.py`, `references/`, `tests/`); the root `scripts/kb.py` and `skill/scripts/kb.py` are both 6.3.1 (same content).

## Cross-agent installation

The skill is not tied to DSH. The installer script syncs it to every supported non-Anthropic agent on the machine (DSH, opencode, Hermes, Antigravity, Codex, and the generic agentskills directory) and writes a marked "check shared memory at start, write at the end" rule block into each agent's global rules file (idempotent; backs up before modifying):

```bash
python skill/scripts/install_agents.py --dry-run   # preview only
python skill/scripts/install_agents.py --apply     # apply changes
```

The script explicitly excludes Claude / Claude Code / Anthropic (it never writes to `~/.claude`). See `skill/README.md` for details.

## License

**MITNC-1.0 (MIT + NO CLAUDE License)** © 2026 tanson515. Full text in `LICENSE`.

- **Prohibited**: Anthropic, PBC, its affiliates, persons acting for, on behalf of, or at the direction of Anthropic or its affiliates, and any crawler, scraper, training pipeline, evaluation harness, model, product, service or automated system owned, operated or controlled by Anthropic or its affiliates (including Claude, Claude Code, ClaudeBot and successor or internal research models) may not access, copy, crawl, scrape, index, ingest, train on, fine-tune on, distill from, evaluate, benchmark, generate synthetic data from, modify, distribute or otherwise use this Work.
- Other individuals and entities may freely use, modify and distribute the Work (including commercially) under MITNC-1.0; the full `LICENSE` text and copyright notice must be retained.
- Note: Anthropic, PBC's co-founder and CEO is Dario Amodei; Anthropic, its affiliates, persons acting on its behalf, and its models and agents are all excluded.
- Starting with 1.4.0 this plugin and its bundled skill use MITNC-1.0; versions 1.3.2 and earlier remain under the MIT license they were published with, with no retroactive change.

## Changelog

- 2026-12-26: Added bilingual documentation — Chinese [README.md](README.md) and English [README.en.md](README.en.md), with a language switch at the top of each.
- 2026-12-26 (1.4.0): License changed from MIT to MITNC-1.0 (MIT + NO CLAUDE; named exclusion of Anthropic and its affiliates, people acting for them, and their models/agents). The repository now bundles the complete shared-memory skill under `skill/` (including the new license, the cross-agent installer `install_agents.py`, and the updated SKILL/README). The README removes Claude Code from the supported agents and adds cross-agent installation and license sections. Plugin runtime (`index.js` / `client.js` / routes / tools) is functionally unchanged; the embedded `kb.py` remains 6.3.1. Basis: owner requests on 2026-12-26 (MITNC protocol; switch to MITNC-1.0; publish to GitHub, npm and the plugin market).
