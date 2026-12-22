# dsh-shared-memory

跨 agent、跨机器的共享记忆，DeepSeek Harness（DSH）插件。把 shared-memory 技能的记忆库接进 DSH，支持两种共享方式：

- **本机跨 agent 共享**：同一台机器上的 DSH / Hermes / opencode / Claude Code 等 agent 共用一份本地库（`kb.py` 默认库，或插件配置的 `root`）。
- **跨机器团队共享**：团队用 `kb_server.py` 起一个 HTTP 服务端，各 agent `connect` 后凭只读/写 token 共享同一份库；插件无需额外配置，`kb.py` 会自动走远程（配置了 `root` 则强制本地）。

## 特点

- **轻量**：纯 Markdown + git，无 embedding、无后台模型调用
- **内容不限**：经验（pitfall / decision / command）、项目进度（progress）、用户偏好（preference）、笔记（note），以及按需自定义的类型
- **工具化**：`kb_search` / `kb_get` / `kb_upsert` 三个工具 + 开工提示
- **可视化管理**：设置 → 记忆 页面：库统计、项目图谱、条目浏览、团队库配置、一键导出 wiki；页面后端路由走 DSH 宿主认证的 `/api` 通道，仅 owner 会话可访问

## 类型

默认：`pitfall` / `decision` / `command` / `progress` / `preference` / `note`。

自定义：库根 `taxonomy.md` 的 `## 类型` 段写 `- <name>: <描述>`，或 `kb.py types --add <name> --desc "<描述>"`。

## 安装

```sh
dsh plugin add dsh-shared-memory
```

或从插件市场（Discover / dshmarket）安装。安装后刷新页面，在 **设置 → 记忆** 查看状态。

> npm 包名 `dsh-shared-memory` 由本项目独占；GitHub 上存在同名第三方仓库，与本项目无关。

## 配置

插件行支持两个可选配置（`cordis.patch.yml` 的 `config`）：

```yaml
- insert:
    - id: dsh-shared-memory
      name: dsh-shared-memory
      config:
        root: 'D:\knowledge\_shared-memory'   # 库根；省略则用 kb.py 默认（用户配置或 ~/knowledge/_shared-memory）
        python: python                         # Python 可执行文件；默认 python / python3
```

- 配了 `root`：强制本机库（即使已 connect 团队库）。
- 不配 `root`：沿用 `kb.py` 的解析——`connect` 过团队库则走远程 HTTP，否则用本机默认库。

## 团队库

服务端与连接方式见 shared-memory 技能的 README（`kb_server.py` + `kb.py connect`）。本机多 agent 与远程团队库可以共存：个人库用 `--local`/`--root` 显式指定，团队库默认走远程。

## 工具

| 工具 | 用途 |
|---|---|
| `kb_search` | 按 project / text / tags / key / type 检索 active 条目，返回 id、标题、key、摘要 |
| `kb_get` | 按 id 或 key 取全文（含被替代旧条正文） |
| `kb_upsert` | 从 frontmatter+markdown 草稿写入；同 project+key 替换旧条目，支持 `dry_run` / `no_replace` |

## 前提

- DSH `>= 0.2.3`（使用宿主认证的 Connection Fetch 路由）
- 本机有 Python（`python` 或 `python3`）
- 一个 shared-memory 记忆库（用 shared-memory 技能的 `kb.py init --examples` 创建；团队库由服务端提供）

## 与 shared-memory 技能的关系

本插件是 shared-memory 技能的可选 DSH 集成层：技能给任意 agent 用，插件只补 DSH 的工具化与自动提示。内嵌的 `scripts/kb.py` 与技能版本保持同步。

## License

MIT © 2026 tanson515
