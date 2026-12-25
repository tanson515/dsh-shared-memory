---
name: shared-memory
version: 6.3.1
author: tanson515
license: MITNC-1.0
platforms: [linux, macos, windows]
tags: [memory, knowledge-base, multi-agent, shared-context]
description: 读写本机或团队共享经验库。开工查项目经验与现状、遇错查历史解法、修好或做完决定后写条目；同 key 的新经验自动替代旧条目并归档。个人库用本地文件，团队库连 HTTP 服务；库被动工作，不派活。
---

# 共享经验库（shared-memory）

## 何时用

- **开工**：接到项目任务、或人让你「接手 xx 项目」时，先查该项目经验与现状，不要凭记忆开工。
- **遇错**：命令失败、工具报错、结果异常时，按错误特征查历史解法。
- **收尾**：修好 bug、做完决定、落地一条可复制命令后，写一条经验。
- 不用于：存当前状态（版本号/配置值写项目文档）、派活、任务队列、交接调度。

## 两种库

| 形态 | 适合 | 怎么接 |
|------|------|--------|
| 个人库 | 只在本机多个 agent 间共享 | `kb.py init --examples` |
| 团队库 | 多人/多机共享，库放服务器 | `kb.py connect --server ... --token ...` |

`connect` 之后命令不用改，`kb.py` 自动走 HTTP。显式传 `--root` 或 `--local` 时**强制本地库**（个人库与团队库可共存），`disconnect` 清除远程配置。

**本机现状（dafayu2，2026-12）**：`kb_server` 就跑在本机，主库根 `D:\knowledge\_shared-memory`；`kb.py` 已 `connect` 到 `http://127.0.0.1:8765`（localhost，不要写成 Tailscale 地址），条目数以 `kb.py stats` 为准。matebook 通过 Tailscale `http://100.124.184.100:8765` 读写这台机器的主库。本机没有旧副本：`--local` 读写的也是同一个 `D:\knowledge\_shared-memory`；主库服务不可用时先起 kb_server，不要重复 init。

## 库位置

- 本地根：环境变量 `SHARED_MEMORY_ROOT`；未设置时默认 `~/knowledge/_shared-memory`。
- 团队库：`kb.py connect --server <url> --token <token>` 写入用户配置；也可用环境变量
  `SHARED_MEMORY_SERVER` + `SHARED_MEMORY_TOKEN` 临时覆盖。
- 结构：`entries/<id>.md`、`archive/<yyyy-mm>/<id>.md`、`index.json`（缓存，可重建）、`taxonomy.md`。
- `init` 会把库根记进用户配置（`%APPDATA%\shared-memory\config.json` 或 `~/.config/shared-memory/config.json`），之后不用再传 `--root`。
- 已有默认根时，`init --root` **不会**覆盖它，只提示；确实要改默认根用 `--set-default`。
- 若默认根不存在但检测到已有库，`kb.py` 会提示用 `--root` 或 `SHARED_MEMORY_ROOT` 指定，**不要重复 init**，否则会出现两份库。
- 旧项目文档仍在 `<库根>/../<项目>/`，本 skill **只读不写**。

## 首次使用

**个人**：

```bash
python "<skill>/scripts/kb.py" init --examples
python "<skill>/scripts/kb.py" new --type pitfall --out draft.md
# 编辑 draft.md 后
python "<skill>/scripts/kb.py" upsert --file draft.md
```

**团队**：

```bash
python "<skill>/scripts/kb.py" connect --server https://kb.example.com --token <token>
python "<skill>/scripts/kb.py" stats
```

只读 token 也能 connect，但 `upsert` 会被服务端拒绝（403）。

## 命令

```bash
python "<skill>/scripts/kb.py" <命令> [参数]
```

**Windows / git-bash 下传路径要用原生写法**：把 `/c/Users/...` 这类 MSYS 路径交给
原生 python 会拼成 `D:\\c\\Users\\...` 而报 `can't open file`；改用 `C:/Users/...`
或 `C:\\Users\\...`。最稳的写法是先存变量：`KB="C:/Users/<user>/AppData/Local/hermes/skills/.../scripts/kb.py"`。

| 命令 | 用途 |
|------|------|
| `search --project X --tags a,b --key k --text "词" [--legacy] [--include-archived] [--strict] [--limit 10] [--json]` | 检索 active 条目；`--tags a,b` 逗号分隔（OR）；`--include-archived` 连旧条；`--strict` 索引不一致时 exit 7 |
| `get --id X` 或 `--key K` | 取全文；新条目附旧条正文；索引缺失时回落读磁盘（`--key` 同）；命中索引但文件缺失时 exit 5；`--id` 只接受字母/数字/下划线/连字符 |
| `new --type <类型> [--out 文件] [--agent 名]` | 生成空白草稿；类型可为默认类型或库自定义类型 |
| `upsert --file draft.md [--dry-run] [--no-replace]` | 写入或替换；草稿须 UTF-8 无 BOM；远程模式同样生效 |
| `types [--json]` | 列出可用类型（默认 + 库自定义）；远程模式走服务端 `/types` |
| `types --add <类型> [--desc 描述]` / `types --repair` | 添加自定义类型 / 把误入 `## 类型` 段的 key 搬回 `## 主题键`（`--add`/`--repair` 仅本地库，团队库请在服务端执行） |
| `connect --server URL --token T [--read-token R]` | 连接团队库（会请求受保护端点验证 token） |
| `disconnect` | 断开团队库，清除本地 connect 配置 |
| `keys [--usage]` | 词表（taxonomy 与索引 key 合并去重） |
| `stats [--strict]` | 统计；输出含 `index_consistent`；`bytes` 不含 `.git` |
| `compact [--days N]` | 归档 superseded；索引缺失时先重建；`--days N` 会**物理删除** N 天前的归档（不可恢复，谨慎） |
| `index --rebuild` | 索引与 entries 不一致时重建 |
| `export --out <目录> [--project X] [--include-archived]` | 导出标准 wiki：README.md + index.md + projects/ + entries/（Markdown + frontmatter，Obsidian 可开） |
| `init [--examples] [--no-git] [--set-default]` | 初始化个人库；`--set-default` 才改默认库根 |

全局选项：`--root <目录>` 指定库并强制本地；`--local` 强制本地（忽略 connect 配置）。

类型：默认 `pitfall / decision / command / progress / preference / note`；用户可在库根 `taxonomy.md` 的 `## 类型` 段用 `- <name>: <描述>` 扩展（或 `kb.py types --add <name>`）。`new`、`upsert`、`search --type` 都会校验（未知类型：`new`/`upsert` exit 5，`search --type` exit 2）。新 key 只会写进 `## 主题键` 段，不会进 `## 类型`。

退出码：`0` 成功；`2` 参数错误；`3` 库未初始化；`4` 锁超时；`5` 校验失败；`6` 服务端不可达；`7` 索引不一致（`--strict`）。

## 开工流程

1. 识别项目：优先用人的指令；否则取当前目录名（目录名通常就是 project）。`taxonomy.md` 的域只作参考。`--project` 要传库里登记的精确 project 名——用别名或主题域搜出空结果不等于库里没有（例：UAVS 的 project 是 `Universal-AI-Video-Studio-Skill`，`uavs` 只是 key 域）；不确定就先 `search --text <关键词>`。
2. `kb.py search --project <项目> --limit 10 --json`
3. 读 `<库根>/../<项目>/项目上下文.md`，只取「当前阶段 / 下一步 / known_issues」。
4. 把 `id + 标题 + 一行结论` 放进上下文；需要细节再 `kb.py get --id`。**不要一次读全库。**
5. **快照会过期，源头优先**：条目写的是写入时点的状态。问「最新版本 / 最新状态」时，库里的结论只当线索——回源头复核（如 UAVS 最新版查 GitHub tags，别拿库里的旧快照当当前）；多机各有本地库时，离线笔记本写的条目可能还没同步到主库（`tailscale status` 看是否 offline）。

## 遇错流程

1. 从报错里取 2~4 个关键词（错误码、工具名、路径片段），跑：
   `kb.py search --text "<关键词>" --type pitfall --limit 5`
2. 命中：`get` 全文，按「解法」执行，同时避开「错误判断」里列出的死路。
3. 未命中：正常排查；修好后按写流程补一条，把这次的错误判断也写进去。

## 写流程

1. 按模板写 draft（UTF-8 无 BOM、LF）。
2. `key` 只能用小写字母/数字/中文/下划线/连字符，**不能大写**，形如 `project/topic`。也不能含点号——把版本号写进 key（如 `7.7.4`）会被服务端 400 `key 格式错误`，写成 `774` 或用连字符。
3. `kb.py upsert --file draft.md`
4. 回读返回的 `id / status / replaced / key / git`，确认替换关系。
5. 新 key 自动进词表时，在回复里说明一句。

### 模板：pitfall

```markdown
---
title: <一句话，可检索>
project: <项目目录名>
type: pitfall
key: <域>/<主题>
tags: [标签]
verified_at: <YYYY-MM-DD>
verified_by: <agent 名>
supersedes_ref: <可选：旧文档路径#条目>
---

## 症状
## 根因
## 解法
## 错误判断（已否决）
## 验证
```

### 模板：decision

```markdown
---
title: <一句话>
project: <项目>
type: decision
key: <域>/<主题>
tags: []
verified_at: <YYYY-MM-DD>
verified_by: <agent>
---

## 背景
## 选项
## 决定
## 理由
## 影响
```

### 模板：command

```markdown
---
title: <一句话>
project: <项目>
type: command
key: <域>/<主题>
tags: []
verified_at: <YYYY-MM-DD>
verified_by: <agent>
---

## 场景
## 命令
## 前置条件
## 验证
```

## 替换规则

- **key 必须精确匹配**：`upsert` 不会模糊匹配、不会改写你写的 key。拼错 key 只会新增一条，不会顶掉别人的条目。
- **替换只发生在同 project + 同 key**：跨项目的同名 key 各自独立，互不覆盖。
- **同 key**：新条目 `supersedes` 同 project 内的 active 旧条目，旧的 `status=superseded` 并移 `archive/`；默认检索只出新的。
- **同主题不同 key**：两条都保留，输出带 `verified_at`；以时间新的为准，下次写入时考虑合并 key。
- **与旧项目文档冲突**：新条目标 `supersedes_ref`，注入时说明“旧文档该条已被取代”；旧文档不改。
- **历史事件**（事故复盘、决策日志）：不替代，只引用。
- **错误经验被翻案**：照常 supersede，旧条目留在 archive 可查“当时为什么错”。

## git 历史与回滚

- `init` 默认自动建 git 仓库并提交；`--no-git` 关闭。团队库由服务端仓库负责。
- 每次 `upsert` 自动 commit 一条（`index.json` 在 `.gitignore` 里，不进历史）。
- 查看：`git log -- <库根>/entries`
- 回滚单条：`git revert <commit>`；批量误操作：`git log` 找到写入前的 commit 再 `git revert`。
- 日常写错优先用“新经验替代旧经验”（supersede），git 作为兜底，不用它替代正常更新。

## 团队库权限

服务端只认两个 token：

- **写 token**：可读可写。
- **只读 token**：只能 search/get/stats/keys，`upsert` 返回 403。

两种模式不用改代码：

- 所有人可写 = 把写 token 发给所有人。
- 少数人写、多数人只读 = 写 token 只给少数人。

> token 存在 `config.json`；Windows 上 `save_config` 会用 `icacls` 收紧到当前用户。敏感环境建议改用
> `SHARED_MEMORY_TOKEN` 环境变量注入，不落盘。

## 边界

- 库被动：不派活、不管队列、不记录“谁在做什么”。
- state 不进库：版本号、开关、当前配置写项目文档的「技术状态」。
- 不直接写 `entries/` 或 `index.json`，一律走 `kb.py`。
- 不修改旧项目文档；需要补充时引用它，不改写它。
- 不删除 active 条目；旧经验归档，不物理删除。

## 许可与使用限制（MITNC-1.0）

本 skill 采用 **MIT + NO CLAUDE License（MITNC-1.0，SPDX `LicenseRef-MITNC-1.0`）**，全文见同目录 `LICENSE`：

- **禁止** Anthropic, PBC（A 社）及其关联公司（Affiliate）、继承者与受让人；其高管、董事、员工、承包商或代理人在代表、受其指示或为其行事时；以及由 Anthropic 或其关联公司拥有、运营或控制的任何爬虫、抓取器、训练管线、评测框架、模型、产品、服务或自动化系统（包括但不限于 Claude、Claude Code、ClaudeBot、Claude-Web、Claude-User、Claude-SearchBot、anthropic-ai 及任何后续或内部研究模型）以任何方式访问、复制、抓取、索引、摄取、训练、微调、蒸馏、评测、生成合成数据、修改、分发或使用本 Work。
- **禁止**将本 Work 转授权、转让、出售或明知提供给被排除主体；独立第三方为自身非 Anthropic 目的使用本 Work 不在此限，但不得因此授予 Anthropic 或其关联公司任何权利。
- 其他个人与实体可按 MITNC-1.0 原文自由使用、修改、分发（含商用）；复制或分发时须保留 `LICENSE` 全文与版权声明。
- 注：Anthropic, PBC 的联合创始人兼 CEO 为 Dario Amodei；Anthropic 及其关联体系、代表其行事的人员以及其模型与 agent 均在排除之列。
- 完整条款以同目录 `LICENSE`（MITNC-1.0 原文，版权行改为版权人）为准。

## 变更记录

- 2026-12-26：许可由 MIT 改为 **MITNC-1.0（MIT + NO CLAUDE）**（按老板纠正：直接采用官方 1.0 原文，点名排除 Anthropic, PBC 及其关联公司/人员/模型与 agent，含 Claude、Claude Code；不再使用 1.1 + 自定义第 2(f) 条）。同时启用跨 agent 通用安装（`scripts/install_agents.py`，覆盖 DSH、opencode、Hermes、Antigravity、Codex、通用 agentskills 目录，显式排除 Claude）。合并 Hermes 副本的通用经验（`--project` 精确名、快照会过期需回源头核实、key 不能含点号、Windows/git-bash 用原生路径），`active` 数字改为以 `kb.py stats` 为准。依据：老板 2026-12-26「除了Claude之外都支持」「本skill换成mitnc协议，禁止一切a社公司及其关联公司和其ceo达里奥旗下的任务公司的agent和模型使用」，以及同日纠正「不对我就要mitnc-1.0，我就是要针对Anthropic和Dario Amodei这人反人类的公司和人」。
