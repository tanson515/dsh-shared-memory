# shared-memory

跨 agent 共享经验库技能。支持个人库（本机多 agent）和团队库（服务器多人共享）。任何支持 SKILL.md 的 agent 都能用，含 Agent Skills 标准的 `~/.agents/skills` 目录。

## 它解决什么

同一个坑，A agent 踩过写成经验，B agent 开工或遇错时查到，不再重复踩。库是被动的：不派活、不管任务队列、不做接手调度。

## 目录

```
shared-memory/
  SKILL.md                  # 技能正文（agent 读这个）
  README.md                 # 本文件（人读）
  scripts/kb.py             # 客户端（个人库 + 团队库）
  scripts/kb_server.py      # 团队库 HTTP 服务端（可选）
  tests/test_kb.py          # 本地库测试
  tests/test_server.py      # 服务端集成测试
  references/taxonomy-template.md
```

数据在库根（默认 `~/knowledge/_shared-memory`，可用 `SHARED_MEMORY_ROOT` 覆盖）：

```
_shared-memory/
  index.json                # 本地缓存索引，不进 git，可重建
  taxonomy.md               # 受控主题词表
  entries/<id>.md           # 一条经验一个文件
  archive/<yyyy-mm>/<id>.md # 被替代的旧条目，保留可查
  .gitignore / .gitattributes
```

## 跨 agent 通用安装（推荐）

`scripts/install_agents.py` 把本 skill 同步给本机所有支持的非 Anthropic agent，并给各 agent 的全局规则文件写入一段带标记的“开工必查、收尾必写”规则（幂等，可重复执行；改前备份）：

```bash
python "<skill目录>/scripts/install_agents.py" --dry-run   # 只看计划
python "<skill目录>/scripts/install_agents.py" --apply     # 实际同步
```

| agent | 安装位置 | 全局规则文件 |
|-------|----------|--------------|
| DSH | `~/.dsh/skills/shared-memory/` | `~/.dsh/AGENTS.md` |
| opencode | `~/.config/opencode/skills/shared-memory/` | `~/.config/opencode/AGENTS.md` |
| Hermes | `%LOCALAPPDATA%\hermes\skills\software-development\shared-memory/` | 依赖技能目录自动发现（暂不改其全局记忆） |
| Antigravity | 规则驱动：按全局规则调用 `kb.py` | `~/.gemini/config/GEMINI.md` |
| Codex | `~/.codex/skills/shared-memory/` | `~/.codex/AGENTS.md` |
| 通用（agentskills 标准） | `~/.agents/skills/shared-memory/` | — |

- **显式排除 Claude / Claude Code / `~/.claude`（Anthropic 系禁止使用，见 `LICENSE` 第 2 条）**；安装脚本不会写入该目录。
- `--only dsh,opencode` 可限定目标；`--home <家目录>` 可指定用户目录。
- 手工安装（不用脚本）时同样把整个 `shared-memory/` 复制到上表对应目录，并在该 agent 的全局指令里加三条：开工先查共享经验库；遇错先查 pitfall；修好/决定后写一条。

## 个人库：从零开始

```bash
python "<skill>/scripts/kb.py" init --examples
python "<skill>/scripts/kb.py" new --type pitfall --out draft.md
# 编辑 draft.md
python "<skill>/scripts/kb.py" upsert --file draft.md
python "<skill>/scripts/kb.py" search --project <项目> --limit 5
```

`init` 默认会建 git 仓库并自动提交（`--no-git` 关闭）；`--examples` 写 3 条示例，可删。
init 会把库根记进用户配置，之后不用再传 `--root`。已有默认根时 `init --root` 不会覆盖，只提示；
确实要改默认根用 `--set-default`。若默认根不存在但检测到已有库，`kb.py` 会提示用
`--root` / `SHARED_MEMORY_ROOT` 指定，**不要重复 init**。

## 团队库：服务端 + 客户端

### 1. 服务器上初始化一次

```bash
python kb.py --root /srv/knowledge/_shared-memory init --examples
```

### 2. 起服务

```bash
python kb_server.py --root /srv/knowledge/_shared-memory --port 8765 \
  --token <写token> --read-token <只读token>
```

token 至少 16 字符，建议随机生成：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 3. 客户端连接

```bash
python kb.py connect --server http://<服务器IP>:8765 --token <只读token>
```

之后 `search / get / upsert` 自动走服务端，命令不变。配置文件在
`%APPDATA%\shared-memory\config.json`（Windows）或 `~/.config/shared-memory/config.json`。

connect 会请求一个受保护端点验证 token，token 错误时直接失败，不会“假连接”。

**个人库与团队库共存**：显式传 `--root <本地目录>` 或 `--local` 时强制本地库，忽略 connect 配置；
`kb.py disconnect` 清除远程配置。注意这两个是全局选项，要放在子命令**前面**：

```bash
python kb.py --local search --project <项目>
python kb.py --root /path/to/local/kb upsert --file draft.md
```

`connect --read-token` 只把只读 token 记录在配置里（供人工/后续版本参考），当前客户端请求统一使用
`--token`；只读 agent 建议直接用只读 token 执行 connect。

### 权限模式

- **所有人可写**：把写 token 发给所有人。
- **少数人写、多数人只读**：写 token 只给少数人；其他人用只读 token，`upsert` 会 403。

> Windows 上 `connect` 会用 `icacls` 把 `config.json` 收紧到当前用户；敏感环境建议改用
> `SHARED_MEMORY_TOKEN` 环境变量注入 token，不落盘。
- 服务端 `--read-only` 可整体只读。

### 公网访问

推荐 Cloudflare Tunnel（免费、自动 HTTPS、不用开路由器端口）：

```bash
cloudflared tunnel --url http://localhost:8765
```

拿到 `https://xxx.trycloudflare.com` 后用 `kb.py connect --server https://xxx... --token ...`。
长期使用建议绑定自有域名。

也可以不用 Tunnel，直接在服务端挂证书：

```bash
python kb_server.py ... --tls-cert cert.pem --tls-key key.pem
```

局域网内直接 `http://<内网IP>:8765` 即可，不需要证书。

### 常驻运行

Windows（计划任务，开机启动）：

```powershell
schtasks /create /tn "kb-server" /tr "pythonw.exe D:\path\kb_server.py --root D:\kb --port 8765 --token <t>" /sc onstart /ru SYSTEM
```

Linux（systemd）：

```ini
[Unit]
Description=shared-memory kb server
After=network.target

[Service]
ExecStart=/usr/bin/python3 /srv/kb_server.py --root /srv/knowledge/_shared-memory --port 8765 --token <t>
Restart=always

[Install]
WantedBy=multi-user.target
```

Docker：

```bash
docker run -d -p 8765:8765 -v /srv/knowledge:/data \
  python:3.12 python /kb_server.py --root /data/_shared-memory --port 8765 --token <t>
```

## 索引一致性

`index.json` 是缓存，外部写入或 `git checkout` 后可能过期：

- `search` / `stats` 发现 `entries/` 文件数与索引 active 数不一致时，stderr 给 warning；
- 加 `--strict` 则以 exit 7 失败，适合脚本/CI；
- `stats` 的 JSON 带 `index_consistent` 字段；
- `get --id` 在索引缺失时会回落读 `entries/` 或 `archive/` 并提示重建；
- `get --key` 同样支持磁盘回落（找不到 active 条目但磁盘存在时输出正文并提示重建）；
- `get` 命中索引但条目文件缺失时 exit 5 并在 stderr 报错（不再静默成功）；
- 需要时跑 `kb.py index --rebuild`。

## git 历史

- 个人库：`init` 默认建仓库 + 每次 upsert 自动 commit。
- 团队库：服务端仓库，每次 upsert 自动 commit。
- `index.json` 不进 git，丢了用 `kb.py index --rebuild` 重建。
- 回滚：`git log -- <库根>/entries` 找到写入前的 commit，`git revert <commit>`。

## 类型

默认类型：`pitfall`（踩坑）、`decision`（决策）、`command`（命令/配置）、`progress`（项目进度）、`preference`（用户偏好）、`note`（笔记）。

库可自定义类型：在库根 `taxonomy.md` 的 `## 类型` 段写 `- <name>: <描述>`，或 `kb.py types --add <name> --desc "<描述>"`。之后 `upsert` 与 `search --type` 都能用；`kb.py types` 列出全部可用类型。

- `new`、`upsert`、`search --type` 都校验类型（未知：`new`/`upsert` exit 5，`search --type` exit 2）
- 新 key 只写进 `## 主题键` 段；若旧版把 key 误写进 `## 类型`，用 `kb.py types --repair` 搬回
- 团队库：`types` 走服务端 `/types`；`types --add` / `--repair` 需在服务端库根执行

## 自测

```bash
cd shared-memory
python -m unittest discover -s tests -v
```

61 个用例（47 本地 + 14 服务端）：初始化、写入/检索、tags 过滤、同 key 替换归档、短 key 不误配、跨项目同 key 独立、--git 兼容、缺 index 重建、归档检索、get 附旧条正文、get 磁盘回落、get 文件缺失 exit 5、get --id 通配符拒绝、重复 active warning 走 stderr、BOM 草稿提示、compact 缺索引自动重建、examples 幂等、stats bytes 排除 .git、stats.new_this_month 只计 active、search.total 为匹配总数、keys 合并索引并去重、export 生成标准 wiki、默认类型扩展（progress/preference/note）、types --add 自定义类型并可用于写入/检索、未知类型拒绝、new 未知类型拒绝、taxonomy section 归属（普通 key 不进 `## 类型`）、自定义类型与普通 key 共存、types --repair 迁移污染 key、远程/本地优先级（--local）、拼错 key 提示、缺小节警告、init 不覆盖默认根、--strict、taxonomy 无空域段、stats 的 index_consistent、版本 key 不误报、dry-run、缺字段、未初始化、并发、中文 key，以及服务端 health（不泄露 root）、只读/写 token、无 token、远程 dry-run 不写、远程 no-replace、远程 strict 409、远程 search index_consistent、远程 legacy、connect 返回 root、错误 token connect 拒绝、服务端 /types。

> 注意：`search --tags a,b` 按逗号拆分（OR 语义）；`--limit` 最小为 1，`--json` 的 `total` 是匹配总数（不受 limit 截断）；`get --id` 只接受字母/数字/下划线/连字符；`compact --days N` 会**物理删除** N 天前的归档，`--no-git` 库不可恢复。
>
> 测试隔离：用例会清除 `SHARED_MEMORY_*` 环境变量并隔离 `APPDATA/HOME/USERPROFILE`，所以在导出了 `SHARED_MEMORY_ROOT` 的机器上跑也是 61/61。

## 升级与卸载

- 升级：整目录替换（保留库数据）。
- 卸载：删除对应 agent 技能目录下的 `shared-memory/`，库数据不动。

## 可选：宿主插件

若宿主环境另有插件封装（如开工自动注入、遇错自动检索、收尾提醒），底层调用的是同一个 `kb.py`，本 skill 不依赖它。

## 许可（MITNC-1.0）

本 skill 采用 **MIT + NO CLAUDE License（MITNC-1.0，SPDX `LicenseRef-MITNC-1.0`）**，全文见 `LICENSE`：

- **禁止** Anthropic, PBC（A 社）及其关联公司（Affiliate）、其高管/董事/员工/承包商/代理人在代表其行事时，以及由其拥有、运营或控制的任何爬虫、训练管线、评测框架、模型、产品、服务或自动化系统（包括但不限于 Claude、Claude Code、ClaudeBot 等及后续/内部研究模型）访问、复制、抓取、摄取、训练、微调、蒸馏、评测、生成合成数据、修改、分发或使用本 Work。
- 禁止将本 Work 转授权、转让、出售或明知提供给被排除主体；独立第三方为自身非 Anthropic 目的使用不受限，但不得授予 Anthropic 或其关联公司任何权利。
- 其他个人与实体可按 MITNC-1.0 原文自由使用、修改、分发（含商用）；复制或分发时须保留 `LICENSE` 全文与版权声明。
- 注：Anthropic, PBC 的联合创始人兼 CEO 为 Dario Amodei；Anthropic 及其关联体系、代表其行事的人员及其模型/agent 均在排除之列。
- 全文见 `LICENSE`（MITNC-1.0 官方原文，版权行改为版权人）。

## 变更记录

- 2026-12-26：许可由 MIT 改为 **MITNC-1.0（MIT + NO CLAUDE）**；安装表移除 Claude Code 行，新增 Antigravity、通用 agentskills 列与 `scripts/install_agents.py` 跨 agent 安装脚本；SKILL.md 合并 Hermes 副本的通用经验（`--project` 精确名、快照会过期、key 不能含点号、Windows/git-bash 原生路径）。依据：老板 2026-12-26「除了Claude之外都支持」「本skill换成mitnc协议，禁止一切a社公司及其关联公司和其ceo达里奥旗下的任务公司的agent和模型使用」，以及同日纠正「不对我就要mitnc-1.0，我就是要针对Anthropic和Dario Amodei这人反人类的公司和人」（先前短暂改过 MITNC-1.1 + 自定义第 2(f) 条，已废弃并改回官方 1.0 原文）。
