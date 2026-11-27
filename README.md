# dsh-shared-memory

共享经验记忆，DeepSeek Harness（DSH）插件。把 [shared-memory](https://github.com/tanson515/shared-memory) 技能的经验库接进 DSH：

- **三个工具**：`kb_search`（开工/遇错检索）、`kb_get`（取全文）、`kb_upsert`（写入或替换）
- **开工提示**：系统提示里常驻一句“开工先查、遇错查 pitfall、收尾写一条”
- **设置页**：设置 → 记忆，显示库根、条目数、索引一致性和最近条目

底层调用 shared-memory 技能自带的 `kb.py`（插件内嵌，纯 Node 子进程调用，无第三方依赖）。

## 安装

```sh
dsh plugin add dsh-shared-memory
```

或从插件市场（Discover / dshmarket）安装。安装后刷新页面，在 **设置 → 记忆** 查看状态。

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

## 工具

| 工具 | 用途 |
|---|---|
| `kb_search` | 按 project / text / tags / key / type 检索 active 条目，返回 id、标题、key、摘要 |
| `kb_get` | 按 id 或 key 取全文（含被替代旧条正文） |
| `kb_upsert` | 从 frontmatter+markdown 草稿写入；同 project+key 替换旧条目，支持 `dry_run` / `no_replace` |

## 前提

- 本机有 Python（`python` 或 `python3`）
- 一个 shared-memory 经验库（用 shared-memory 技能的 `kb.py init --examples` 创建）

## 与 shared-memory 技能的关系

本插件是 shared-memory 技能的可选 DSH 集成层：技能给任意 agent 用，插件只补 DSH 的自动注入与工具化。内嵌的 `scripts/kb.py` 与技能版本保持同步。

## License

MIT © 2026 tanson515
