/**
 * dsh-shared-memory — Client half.
 *
 * Renders Settings → Memory: the shared experience library root, counts
 * (active / superseded / keys), index consistency, and the most recent
 * entries. Data comes from the Host half's `GET /dsh-kb/state`; the page
 * only reads, and offers a manual refresh.
 *
 * React comes from the browser module table; no Harness client package is
 * imported. Styling uses `--dsw-alias-*` theme tokens only.
 */

window.__ModuleLoader__.load({
  id: 'dsh-shared-memory',
  factory(require) {
    const React = require('react')
    const h = React.createElement

    /** Dictionary namespace owned by this plugin. */
    const NS = 'dsh-shared-memory'

    const zh = {
      nav: '记忆',
      title: '共享经验记忆',
      subtitle: '开工先查、遇错查 pitfall、收尾写一条',
      refresh: '刷新',
      refreshing: '刷新中…',
      loading: '正在读取共享经验库…',
      errorTitle: '无法读取共享经验库',
      retry: '重试',
      rootLabel: '库根',
      rootNone: '未配置（使用 kb.py 默认库）',
      modeLabel: '共享模式',
      modeLocal: '本机多 agent',
      modeRemote: '远程团队',
      active: '生效条目',
      superseded: '已归档',
      keys: '主题键',
      consistent: '索引一致',
      recentTitle: '最近条目',
      noRecent: '库里还没有条目',
      toolsTitle: '可用工具',
      toolsHint: '本插件向 Agent 注册了 kb_search / kb_get / kb_upsert 三个工具；库来自 shared-memory 技能（kb.py）。',
      updatedAt: '更新于',
      unavailable: '不可用',
      reasonLabel: '原因',
    }

    const en = {
      nav: 'Memory',
      title: 'Shared experience memory',
      subtitle: 'Search before starting, look up pitfalls on errors, write one back when done',
      refresh: 'Refresh',
      refreshing: 'Refreshing…',
      loading: 'Reading the shared experience library…',
      errorTitle: 'Could not read the shared experience library',
      retry: 'Retry',
      rootLabel: 'Library root',
      rootNone: 'Not configured (kb.py default)',
      modeLabel: 'Sharing mode',
      modeLocal: 'Local multi-agent',
      modeRemote: 'Remote team',
      active: 'Active entries',
      superseded: 'Superseded',
      keys: 'Keys',
      consistent: 'Index consistent',
      recentTitle: 'Recent entries',
      noRecent: 'No entries yet',
      toolsTitle: 'Tools',
      toolsHint: 'This plugin registers kb_search / kb_get / kb_upsert for the Agent; the library is driven by the shared-memory skill (kb.py).',
      updatedAt: 'Updated',
      unavailable: 'Unavailable',
      reasonLabel: 'Reason',
    }

    const CSS = `
      .dsh-kb-root { display: flex; flex-direction: column; gap: 14px; padding: 4px 0 12px; }
      .dsh-kb-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
      .dsh-kb-title { font-size: 15px; font-weight: 600; color: var(--dsw-alias-label-primary); }
      .dsh-kb-subtitle { margin-top: 3px; font-size: 12px; color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-btn { flex: none; cursor: pointer; border-radius: 7px; border: 1px solid var(--dsw-alias-border-l3); background: var(--dsw-alias-button-primary-fill); color: var(--dsw-alias-label-primary-foreground); font-size: 12px; padding: 6px 12px; }
      .dsh-kb-btn:hover:not(:disabled) { background: var(--dsw-alias-button-primary-hover); }
      .dsh-kb-btn:disabled { cursor: default; opacity: 0.6; }
      .dsh-kb-card { border: 1px solid var(--dsw-alias-settings-card-stroke); background: var(--dsw-alias-settings-card-fill); border-radius: 10px; padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
      .dsh-kb-cardTitle { font-size: 13px; font-weight: 600; color: var(--dsw-alias-label-primary); }
      .dsh-kb-cardMeta { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
      .dsh-kb-tile { display: flex; flex-direction: column; gap: 4px; border: 1px solid var(--dsw-alias-border-l2); border-radius: 8px; padding: 9px 10px; background: var(--dsw-alias-bg-layer-1); }
      .dsh-kb-tileLabel { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-tileValue { font-size: 15px; font-weight: 600; color: var(--dsw-alias-label-primary); font-variant-numeric: tabular-nums; }
      .dsh-kb-row { display: flex; flex-direction: column; gap: 3px; padding: 7px 8px; border-radius: 6px; background: var(--dsw-alias-bg-layer-1); }
      .dsh-kb-rowTitle { font-size: 12.5px; color: var(--dsw-alias-label-primary); }
      .dsh-kb-rowMeta { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; color: var(--dsw-alias-label-secondary); word-break: break-all; }
      .dsh-kb-note { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); line-height: 1.5; }
      .dsh-kb-error { border-radius: 8px; padding: 9px 12px; font-size: 12px; background: var(--dsw-alias-bg-layer-1); border: 1px solid var(--dsw-alias-state-error-primary); color: var(--dsw-alias-label-primary); }
      .dsh-kb-loading { font-size: 12.5px; color: var(--dsw-alias-label-tertiary); padding: 12px 0; }
    `

    function formatTime(value) {
      if (!value) return '—'
      const date = new Date(value)
      if (Number.isNaN(date.getTime())) return value
      return date.toLocaleString()
    }

    function MemoryPanel(props) {
      const t = props.t
      const [state, setState] = React.useState(null)
      const [loading, setLoading] = React.useState(true)
      const [refreshing, setRefreshing] = React.useState(false)
      const [error, setError] = React.useState(null)
      const [updatedAt, setUpdatedAt] = React.useState(null)

      const load = React.useCallback(async () => {
        try {
          const response = await fetch('/dsh-kb/state', { cache: 'no-store' })
          if (!response.ok) throw new Error('HTTP ' + response.status)
          setState(await response.json())
          setUpdatedAt(new Date().toISOString())
          setError(null)
        } catch (cause) {
          setError(cause instanceof Error ? cause.message : String(cause))
        }
      }, [])

      React.useEffect(() => {
        let alive = true
        void (async () => {
          await load()
          if (alive) setLoading(false)
        })()
        return () => {
          alive = false
        }
      }, [load])

      const refresh = async () => {
        setRefreshing(true)
        await load()
        setRefreshing(false)
      }

      const root = state?.root ?? null
      const stats = state?.stats ?? null
      const recent = state?.recent ?? []

      const children = []

      children.push(
        h('div', { className: 'dsh-kb-head', key: 'head' },
          h('div', null,
            h('div', { className: 'dsh-kb-title' }, t('title')),
            h('div', { className: 'dsh-kb-subtitle' }, t('subtitle')),
          ),
          h('div', { className: 'dsh-kb-actions' },
            h('button', {
              type: 'button',
              className: 'dsh-kb-btn',
              onClick: () => void refresh(),
              disabled: refreshing,
            }, refreshing ? t('refreshing') : t('refresh')),
          ),
        ),
      )

      if (error) {
        children.push(
          h('div', { className: 'dsh-kb-error', key: 'error' },
            t('errorTitle'), ': ', error,
            h('div', { style: { marginTop: '6px' } },
              h('button', { type: 'button', className: 'dsh-kb-btn', onClick: () => void refresh() }, t('retry')),
            ),
          ),
        )
        return h('div', { className: 'dsh-kb-root' }, children)
      }

      if (loading && stats === null) {
        children.push(h('div', { className: 'dsh-kb-loading', key: 'loading' }, t('loading')))
        return h('div', { className: 'dsh-kb-root' }, children)
      }

      children.push(
        h('section', { className: 'dsh-kb-card', key: 'summary' },
          h('div', { className: 'dsh-kb-cardTitle' }, t('rootLabel')),
          h('div', { className: 'dsh-kb-mono' }, root ?? t('rootNone')),
          h('div', { className: 'dsh-kb-cardMeta' },
            t('modeLabel'), ': ',
            state?.mode === 'remote'
              ? t('modeRemote') + (state?.server ? ' · ' + state.server : '')
              : t('modeLocal'),
          ),
          stats !== null
            ? h('div', { className: 'dsh-kb-grid', style: { marginTop: '10px' } },
              h('div', { className: 'dsh-kb-tile' }, h('span', { className: 'dsh-kb-tileLabel' }, t('active')), h('span', { className: 'dsh-kb-tileValue' }, String(stats.active ?? '—'))),
              h('div', { className: 'dsh-kb-tile' }, h('span', { className: 'dsh-kb-tileLabel' }, t('superseded')), h('span', { className: 'dsh-kb-tileValue' }, String(stats.superseded ?? '—'))),
              h('div', { className: 'dsh-kb-tile' }, h('span', { className: 'dsh-kb-tileLabel' }, t('keys')), h('span', { className: 'dsh-kb-tileValue' }, String(stats.keys ?? '—'))),
              h('div', { className: 'dsh-kb-tile' }, h('span', { className: 'dsh-kb-tileLabel' }, t('consistent')), h('span', { className: 'dsh-kb-tileValue' }, stats.index_consistent === true ? '✓' : '✗')),
            )
            : h('div', { className: 'dsh-kb-cardMeta' }, t('unavailable')),
          updatedAt !== null ? h('div', { className: 'dsh-kb-cardMeta' }, t('updatedAt'), ': ', formatTime(updatedAt)) : null,
        ),
      )

      children.push(
        h('section', { className: 'dsh-kb-card', key: 'recent' },
          h('div', { className: 'dsh-kb-cardTitle' }, t('recentTitle')),
          recent.length === 0
            ? h('div', { className: 'dsh-kb-cardMeta' }, t('noRecent'))
            : h('div', { style: { display: 'flex', flexDirection: 'column', gap: '6px' } },
              ...recent.map((entry) => h('div', { className: 'dsh-kb-row', key: entry.id },
                h('div', { className: 'dsh-kb-rowTitle' }, entry.title ?? entry.key ?? entry.id),
                h('div', { className: 'dsh-kb-rowMeta' }, [entry.id, entry.key, entry.project, entry.type].filter(Boolean).join(' · ')),
              )),
            ),
        ),
      )

      children.push(
        h('section', { className: 'dsh-kb-card', key: 'tools' },
          h('div', { className: 'dsh-kb-cardTitle' }, t('toolsTitle')),
          h('div', { className: 'dsh-kb-note' }, t('toolsHint')),
        ),
      )

      children.push(h('style', { key: 'style' }, CSS))

      return h('div', { className: 'dsh-kb-root' }, children)
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        ctx.effect(
          () => ctx.locale.register(NS, { zh, en }),
          'dsh-shared-memory: copy dictionaries',
        )
        const t = ctx.locale.bind(NS)
        ctx.slots.inject('settings.section', () =>
          ctx.slots.register({
            name: 'settings.section',
            id: 'dsh-shared-memory',
            order: 91,
            label: () => t('nav'),
            inject: () => ({ t }),
          }, MemoryPanel),
        )
      },
    }
  },
})
