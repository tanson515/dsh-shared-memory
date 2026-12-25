# 主题词表模板

> 复制到库根 `taxonomy.md` 后按需增删。写入时 `kb.py` 只做精确 key 匹配；同域近似 key 仅提示、不改写。

## 主题键

- project/topic
- example/pitfall
- team/decision

## 类型

默认类型（内置于 kb.py，无需列出）：pitfall / decision / command / progress / preference / note。
自定义类型写在这里，格式 `- <name>: <描述>`，例如：

- team-note: 团队笔记
- runbook: 值班手册

## 合并日志

（同义 key 合并时在此记录：旧 key → 新 key，日期，原因）
