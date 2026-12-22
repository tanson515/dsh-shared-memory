/**
 * dsh-shared-memory — Client half.
 *
 * Settings → Memory, with three tabs:
 *   Overview — sharing mode, library stats (size / entries / keys), a small
 *              project graph, and the most recent entries.
 *   Browse   — filterable entry list with full-text detail.
 *   Settings — library root, team server (connect / disconnect), and a
 *              one-click wiki export.
 *
 * Data comes from the Host half's authenticated /api/dsh-kb/* routes. React comes from the
 * browser module table; styling uses `--dsw-alias-*` theme tokens only.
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
      title: '共享记忆',
      subtitle: '轻量级 · 跨 agent · 跨机器（本机共享或团队 HTTP 服务端）',
      refresh: '刷新',
      refreshing: '刷新中…',
      loading: '正在读取共享经验库…',
      errorTitle: '无法读取共享经验库',
      retry: '重试',
      tabOverview: '概览',
      tabBrowse: '浏览',
      tabSettings: '设置',
      rootLabel: '库根',
      rootNone: '未配置（使用 kb.py 默认库）',
      modeLabel: '共享模式',
      modeLocal: '本机多 agent',
      modeRemote: '远程团队',
      sizeLabel: '库大小',
      active: '生效条目',
      superseded: '已归档',
      keys: '主题键',
      consistent: '索引一致',
      graphTitle: '知识库概览',
      graphEmpty: '库里还没有条目',
      recentTitle: '最近条目',
      noRecent: '还没有条目',
      updatedAt: '更新于',
      unavailable: '不可用',
      filterProject: '全部项目',
      filterType: '全部类型',
      searchPlaceholder: '搜索标题 / 正文 / key…',
      noMatch: '没有匹配的条目',
      detailTitle: '条目详情',
      close: '关闭',
      detailLoading: '读取中…',
      rootHint: '填写本机库目录，留空并保存则恢复 kb.py 默认库',
      saveRoot: '保存目录',
      clearRoot: '恢复默认',
      teamTitle: '团队共享库',
      teamHint: '填写服务端地址与 token 连接后，工具会自动走远程（HTTP）。',
      server: '服务端地址',
      token: '写 token（或只读 token）',
      readToken: '只读 token（可选）',
      connect: '连接',
      disconnect: '断开',
      connected: '已连接',
      disconnected: '已断开',
      exportTitle: '导出为 wiki',
      exportHint: '导出标准 Markdown 目录：README.md + index.md + projects/ + entries/，可直接被 Obsidian 或单机 agent 使用。',
      exportOut: '导出目录（留空则用临时目录）',
      exportBtn: '开始导出',
      exporting: '导出中…',
      exportDone: '导出完成',
      operationFailed: '操作失败',
    }

    const en = {
      nav: 'Memory',
      title: 'Shared memory',
      subtitle: 'Lightweight · cross-agent · cross-machine (local or a team HTTP server)',
      refresh: 'Refresh',
      refreshing: 'Refreshing…',
      loading: 'Reading the shared experience library…',
      errorTitle: 'Could not read the shared experience library',
      retry: 'Retry',
      tabOverview: 'Overview',
      tabBrowse: 'Browse',
      tabSettings: 'Settings',
      rootLabel: 'Library root',
      rootNone: 'Not configured (kb.py default)',
      modeLabel: 'Sharing mode',
      modeLocal: 'Local multi-agent',
      modeRemote: 'Remote team',
      sizeLabel: 'Library size',
      active: 'Active entries',
      superseded: 'Superseded',
      keys: 'Keys',
      consistent: 'Index consistent',
      graphTitle: 'Knowledge overview',
      graphEmpty: 'No entries yet',
      recentTitle: 'Recent entries',
      noRecent: 'No entries yet',
      updatedAt: 'Updated',
      unavailable: 'Unavailable',
      filterProject: 'All projects',
      filterType: 'All types',
      searchPlaceholder: 'Search title / body / key…',
      noMatch: 'No matching entries',
      detailTitle: 'Entry detail',
      close: 'Close',
      detailLoading: 'Loading…',
      rootHint: 'Absolute path of a local library; save empty to fall back to kb.py default.',
      saveRoot: 'Save root',
      clearRoot: 'Reset',
      teamTitle: 'Team library',
      teamHint: 'After connecting to a server, tools go remote over HTTP.',
      server: 'Server URL',
      token: 'Write token (or read token)',
      readToken: 'Read token (optional)',
      connect: 'Connect',
      disconnect: 'Disconnect',
      connected: 'Connected',
      disconnected: 'Disconnected',
      exportTitle: 'Export as wiki',
      exportHint: 'Exports README.md + index.md + projects/ + entries/ as plain Markdown for Obsidian or a local agent.',
      exportOut: 'Export directory (blank = temp dir)',
      exportBtn: 'Export',
      exporting: 'Exporting…',
      exportDone: 'Exported',
      operationFailed: 'Operation failed',
    }

    const CSS = `
      .dsh-kb-root { display: flex; flex-direction: column; gap: 14px; padding: 4px 0 12px; }
      .dsh-kb-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
      .dsh-kb-title { font-size: 15px; font-weight: 600; color: var(--dsw-alias-label-primary); }
      .dsh-kb-subtitle { margin-top: 3px; font-size: 12px; color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-btn { flex: none; cursor: pointer; border-radius: 7px; border: 1px solid var(--dsw-alias-border-l3); background: var(--dsw-alias-button-primary-fill); color: var(--dsw-alias-label-primary-foreground); font-size: 12px; padding: 6px 12px; }
      .dsh-kb-btn:hover:not(:disabled) { background: var(--dsw-alias-button-primary-hover); }
      .dsh-kb-btn:disabled { cursor: default; opacity: 0.6; }
      .dsh-kb-btn2 { flex: none; cursor: pointer; border-radius: 7px; border: 1px solid var(--dsw-alias-border-l3); background: transparent; color: var(--dsw-alias-label-primary); font-size: 12px; padding: 6px 12px; }
      .dsh-kb-btn2:hover:not(:disabled) { background: var(--dsw-alias-bg-layer-1); }
      .dsh-kb-tabs { display: flex; gap: 6px; border-bottom: 1px solid var(--dsw-alias-border-l2); padding-bottom: 8px; }
      .dsh-kb-tab { cursor: pointer; border: none; background: transparent; color: var(--dsw-alias-label-tertiary); font-size: 12.5px; padding: 4px 10px; border-radius: 6px; }
      .dsh-kb-tab:hover { background: var(--dsw-alias-bg-layer-1); }
      .dsh-kb-tab.active { color: var(--dsw-alias-label-primary); background: var(--dsw-alias-bg-layer-1); font-weight: 600; }
      .dsh-kb-card { border: 1px solid var(--dsw-alias-settings-card-stroke); background: var(--dsw-alias-settings-card-fill); border-radius: 10px; padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
      .dsh-kb-cardTitle { font-size: 13px; font-weight: 600; color: var(--dsw-alias-label-primary); }
      .dsh-kb-cardMeta { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); line-height: 1.5; }
      .dsh-kb-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; }
      .dsh-kb-tile { display: flex; flex-direction: column; gap: 4px; border: 1px solid var(--dsw-alias-border-l2); border-radius: 8px; padding: 9px 10px; background: var(--dsw-alias-bg-layer-1); }
      .dsh-kb-tileLabel { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-tileValue { font-size: 15px; font-weight: 600; color: var(--dsw-alias-label-primary); font-variant-numeric: tabular-nums; }
      .dsh-kb-mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; color: var(--dsw-alias-label-secondary); word-break: break-all; }
      .dsh-kb-note { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); line-height: 1.5; }
      .dsh-kb-error { border-radius: 8px; padding: 9px 12px; font-size: 12px; background: var(--dsw-alias-bg-layer-1); border: 1px solid var(--dsw-alias-state-error-primary); color: var(--dsw-alias-label-primary); }
      .dsh-kb-loading { font-size: 12.5px; color: var(--dsw-alias-label-tertiary); padding: 12px 0; }
      .dsh-kb-row { display: flex; flex-direction: column; gap: 3px; padding: 7px 8px; border-radius: 6px; background: var(--dsw-alias-bg-layer-1); cursor: pointer; }
      .dsh-kb-row:hover { background: var(--dsw-alias-bg-layer-2); }
      .dsh-kb-rowTitle { font-size: 12.5px; color: var(--dsw-alias-label-primary); }
      .dsh-kb-rowMeta { font-size: 11.5px; color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-filters { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
      .dsh-kb-input { border: 1px solid var(--dsw-alias-border-l3); border-radius: 7px; background: var(--dsw-alias-bg-layer-1); color: var(--dsw-alias-label-primary); font-size: 12px; padding: 6px 10px; min-width: 140px; }
      .dsh-kb-input::placeholder { color: var(--dsw-alias-label-tertiary); }
      .dsh-kb-detail { border: 1px solid var(--dsw-alias-border-l2); border-radius: 10px; background: var(--dsw-alias-bg-layer-1); padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }
      .dsh-kb-detailHead { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
      .dsh-kb-pre { margin: 0; white-space: pre-wrap; word-break: break-word; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; color: var(--dsw-alias-label-secondary); line-height: 1.55; max-height: 360px; overflow: auto; }
      .dsh-kb-form { display: flex; flex-direction: column; gap: 8px; }
      .dsh-kb-formRow { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    `

    function formatBytes(value) {
      if (!Number.isFinite(value) || value < 0) return '—'
      if (value < 1024) return value + ' B'
      if (value < 1024 * 1024) return (value / 1024).toFixed(1) + ' KB'
      if (value < 1024 * 1024 * 1024) return (value / 1024 / 1024).toFixed(1) + ' MB'
      return (value / 1024 / 1024 / 1024).toFixed(2) + ' GB'
    }

    function formatTime(value) {
      if (!value) return '—'
      const date = new Date(value)
      return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
    }

    async function api(path, options) {
      const response = await fetch(path, { cache: 'no-store', ...options })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.message || ('HTTP ' + response.status))
      return data
    }

    const jsonPost = (path, body) =>
      api(path, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body ?? {}),
      })

    function Graph({ t, entries }) {
      if (entries.length === 0) return h('div', { className: 'dsh-kb-cardMeta' }, t('graphEmpty'))
      const groups = new Map()
      for (const entry of entries) {
        const project = entry.project || '未分类'
        groups.set(project, (groups.get(project) || 0) + 1)
      }
      const nodes = [...groups.entries()].slice(0, 14)
      const maxCount = Math.max(...nodes.map((item) => item[1]), 1)
      const cx = 300
      const cy = 150
      const radius = 105
      const children = [
        h('circle', { cx, cy, r: 26, fill: 'var(--dsw-alias-button-primary-fill)' }),
        h('text', { x: cx, y: cy + 4, textAnchor: 'middle', fontSize: 11, fill: 'var(--dsw-alias-label-primary-foreground)' }, 'KB'),
      ]
      nodes.forEach((item, index) => {
        const [project, count] = item
        const angle = (2 * Math.PI * index) / nodes.length - Math.PI / 2
        const x = cx + radius * Math.cos(angle)
        const y = cy + radius * 0.72 * Math.sin(angle)
        const r = 8 + 14 * (count / maxCount)
        children.push(
          h('line', { key: 'l-' + project, x1: cx, y1: cy, x2: x, y2: y, stroke: 'var(--dsw-alias-border-l3)', strokeWidth: 1 }),
          h('circle', { key: 'c-' + project, cx: x, cy: y, r, fill: 'var(--dsw-alias-settings-card-fill)', stroke: 'var(--dsw-alias-border-l3)' }),
          h('text', { key: 'n-' + project, x, y: y + 3.5, textAnchor: 'middle', fontSize: 9, fill: 'var(--dsw-alias-label-secondary)' }, String(count)),
          h('text', { key: 'p-' + project, x, y: Math.min(y + r + 12, 286), textAnchor: 'middle', fontSize: 9, fill: 'var(--dsw-alias-label-tertiary)' },
            project.length > 14 ? project.slice(0, 14) + '…' : project),
        )
      })
      return h('svg', { viewBox: '0 0 600 300', width: '100%', height: 'auto', style: { maxHeight: '300px' } }, ...children)
    }

    function MemoryPanel(props) {
      const t = props.t
      const [tab, setTab] = React.useState('overview')
      const [state, setState] = React.useState(null)
      const [entries, setEntries] = React.useState([])
      const [total, setTotal] = React.useState(0)
      const [projects, setProjects] = React.useState([])
      const [filters, setFilters] = React.useState({ project: '', type: '', text: '' })
      const [detail, setDetail] = React.useState(null)
      const [error, setError] = React.useState(null)
      const [notice, setNotice] = React.useState(null)
      const [loading, setLoading] = React.useState(true)
      const [busy, setBusy] = React.useState(false)
      const [updatedAt, setUpdatedAt] = React.useState(null)
      const [rootInput, setRootInput] = React.useState('')
      const [serverInput, setServerInput] = React.useState('')
      const [tokenInput, setTokenInput] = React.useState('')
      const [readTokenInput, setReadTokenInput] = React.useState('')
      const [exportOut, setExportOut] = React.useState('')

      const loadState = React.useCallback(async () => {
        try {
          const data = await api('/api/dsh-kb/state')
          setState(data)
          setUpdatedAt(new Date().toISOString())
          setError(null)
          return data
        } catch (cause) {
          setError(cause instanceof Error ? cause.message : String(cause))
          return null
        }
      }, [])

      const loadEntries = React.useCallback(async (nextFilters) => {
        const query = new URLSearchParams()
        query.set('limit', '500')
        const active = nextFilters ?? filters
        if (active.project) query.set('project', active.project)
        if (active.type) query.set('type', active.type)
        if (active.text) query.set('text', active.text)
        try {
          const data = await api('/api/dsh-kb/list?' + query.toString())
          const list = Array.isArray(data.entries) ? data.entries : []
          setEntries(list)
          setTotal(typeof data.total === 'number' ? data.total : list.length)
          if (!active.project) {
            setProjects([...new Set(list.map((entry) => entry.project).filter(Boolean))].sort())
          }
          setError(null)
        } catch (cause) {
          setError(cause instanceof Error ? cause.message : String(cause))
        }
      }, [filters])

      React.useEffect(() => {
        let alive = true
        void (async () => {
          await Promise.all([loadState(), loadEntries({ project: '', type: '', text: '' })])
          if (alive) setLoading(false)
        })()
        return () => {
          alive = false
        }
      }, [loadEntries, loadState])

      const refreshAll = async () => {
        setBusy(true)
        await Promise.all([loadState(), loadEntries()])
        setBusy(false)
      }

      const openDetail = async (entry) => {
        setDetail({ loading: true, entry })
        try {
          const data = await api('/api/dsh-kb/entry?id=' + encodeURIComponent(entry.id))
          setDetail({ loading: false, entry, text: data.text, warning: data.warning })
        } catch (cause) {
          setDetail({ loading: false, entry, error: cause instanceof Error ? cause.message : String(cause) })
        }
      }

      const applyFilters = (patch) => {
        const next = { ...filters, ...patch }
        setFilters(next)
        void loadEntries(next)
      }

      const runSetting = async (label, action) => {
        setBusy(true)
        setNotice(null)
        setError(null)
        try {
          const result = await action()
          setNotice(label + ': ' + (result?.message ?? 'OK'))
          await Promise.all([loadState(), loadEntries()])
          return result
        } catch (cause) {
          setError((cause instanceof Error ? cause.message : String(cause)))
          return null
        } finally {
          setBusy(false)
        }
      }

      const stats = state?.stats ?? null
      const root = state?.root ?? null
      const mode = state?.mode ?? 'local'
      const server = state?.server ?? null

      const children = []

      children.push(
        h('div', { className: 'dsh-kb-head', key: 'head' },
          h('div', null,
            h('div', { className: 'dsh-kb-title' }, t('title')),
            h('div', { className: 'dsh-kb-subtitle' }, t('subtitle')),
          ),
          h('button', {
            type: 'button',
            className: 'dsh-kb-btn',
            onClick: () => void refreshAll(),
            disabled: busy,
          }, busy ? t('refreshing') : t('refresh')),
        ),
      )

      children.push(
        h('div', { className: 'dsh-kb-tabs', key: 'tabs' },
          ...[['overview', t('tabOverview')], ['browse', t('tabBrowse')], ['settings', t('tabSettings')]].map(([key, label]) =>
            h('button', {
              key,
              type: 'button',
              className: 'dsh-kb-tab' + (tab === key ? ' active' : ''),
              onClick: () => setTab(key),
            }, label),
          ),
        ),
      )

      if (error) {
        children.push(
          h('div', { className: 'dsh-kb-error', key: 'error' },
            t('errorTitle'), ': ', error,
            h('div', { style: { marginTop: '6px' } },
              h('button', { type: 'button', className: 'dsh-kb-btn', onClick: () => void refreshAll() }, t('retry')),
            ),
          ),
        )
      }

      if (notice) {
        children.push(h('div', { className: 'dsh-kb-note', key: 'notice' }, notice))
      }

      if (loading && stats === null && !error) {
        children.push(h('div', { className: 'dsh-kb-loading', key: 'loading' }, t('loading')))
        return h('div', { className: 'dsh-kb-root' }, children)
      }

      if (tab === 'overview') {
        children.push(
          h('section', { className: 'dsh-kb-card', key: 'summary' },
            h('div', { className: 'dsh-kb-cardTitle' }, t('title')),
            h('div', { className: 'dsh-kb-mono' }, root ?? t('rootNone')),
            h('div', { className: 'dsh-kb-cardMeta' },
              t('modeLabel'), ': ',
              mode === 'remote' ? t('modeRemote') + (server ? ' · ' + server : '') : t('modeLocal'),
            ),
            stats !== null
              ? h('div', { className: 'dsh-kb-grid', style: { marginTop: '10px' } },
                h('div', { className: 'dsh-kb-tile' }, h('span', { className: 'dsh-kb-tileLabel' }, t('sizeLabel')), h('span', { className: 'dsh-kb-tileValue' }, formatBytes(stats.bytes))),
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
          h('section', { className: 'dsh-kb-card', key: 'graph' },
            h('div', { className: 'dsh-kb-cardTitle' }, t('graphTitle')),
            h(Graph, { t, entries }),
          ),
        )
        children.push(
          h('section', { className: 'dsh-kb-card', key: 'recent' },
            h('div', { className: 'dsh-kb-cardTitle' }, t('recentTitle')),
            (state?.recent ?? []).length === 0
              ? h('div', { className: 'dsh-kb-cardMeta' }, t('noRecent'))
              : h('div', { style: { display: 'flex', flexDirection: 'column', gap: '6px' } },
                ...(state?.recent ?? []).map((entry) =>
                  h('div', { className: 'dsh-kb-row', key: entry.id, onClick: () => void openDetail(entry) },
                    h('div', { className: 'dsh-kb-rowTitle' }, entry.title ?? entry.key ?? entry.id),
                    h('div', { className: 'dsh-kb-rowMeta' }, [entry.id, entry.key, entry.project, entry.type].filter(Boolean).join(' · ')),
                  ),
                ),
              ),
          ),
        )
      }

      if (tab === 'browse') {
        children.push(
          h('div', { className: 'dsh-kb-filters', key: 'filters' },
            h('select', {
              className: 'dsh-kb-input',
              value: filters.project,
              onChange: (event) => applyFilters({ project: event.target.value }),
            },
              h('option', { value: '' }, t('filterProject')),
              ...projects.map((project) => h('option', { key: project, value: project }, project)),
            ),
            h('select', {
              className: 'dsh-kb-input',
              value: filters.type,
              onChange: (event) => applyFilters({ type: event.target.value }),
            },
              h('option', { value: '' }, t('filterType')),
              h('option', { value: 'pitfall' }, 'pitfall'),
              h('option', { value: 'decision' }, 'decision'),
              h('option', { value: 'command' }, 'command'),
            ),
            h('input', {
              className: 'dsh-kb-input',
              style: { flex: '1 1 200px' },
              placeholder: t('searchPlaceholder'),
              value: filters.text,
              onChange: (event) => applyFilters({ text: event.target.value }),
            }),
            h('span', { className: 'dsh-kb-cardMeta' }, String(total)),
          ),
        )
        children.push(
          h('section', { className: 'dsh-kb-card', key: 'list' },
            entries.length === 0
              ? h('div', { className: 'dsh-kb-cardMeta' }, t('noMatch'))
              : h('div', { style: { display: 'flex', flexDirection: 'column', gap: '6px' } },
                ...entries.map((entry) =>
                  h('div', { className: 'dsh-kb-row', key: entry.id, onClick: () => void openDetail(entry) },
                    h('div', { className: 'dsh-kb-rowTitle' }, entry.title ?? entry.key ?? entry.id),
                    h('div', { className: 'dsh-kb-rowMeta' },
                      [entry.id, entry.key, entry.project, entry.type, entry.verified_at].filter(Boolean).join(' · ')),
                    entry.summary ? h('div', { className: 'dsh-kb-rowMeta' }, entry.summary) : null,
                  ),
                ),
              ),
          ),
        )
      }

      if (tab === 'settings') {
        children.push(
          h('section', { className: 'dsh-kb-card', key: 'root' },
            h('div', { className: 'dsh-kb-cardTitle' }, t('rootLabel')),
            h('div', { className: 'dsh-kb-cardMeta' }, t('rootHint')),
            h('div', { className: 'dsh-kb-form' },
              h('div', { className: 'dsh-kb-formRow' },
                h('input', {
                  className: 'dsh-kb-input',
                  style: { flex: '1 1 260px' },
                  placeholder: root ?? '',
                  value: rootInput,
                  onChange: (event) => setRootInput(event.target.value),
                }),
                h('button', {
                  type: 'button',
                  className: 'dsh-kb-btn',
                  disabled: busy || rootInput.trim() === '',
                  onClick: () => void runSetting(t('saveRoot'), () => jsonPost('/api/dsh-kb/config', { root: rootInput.trim() })),
                }, t('saveRoot')),
                h('button', {
                  type: 'button',
                  className: 'dsh-kb-btn2',
                  disabled: busy,
                  onClick: () => void runSetting(t('clearRoot'), () => jsonPost('/api/dsh-kb/config', { root: '' })),
                }, t('clearRoot')),
              ),
            ),
          ),
        )
        children.push(
          h('section', { className: 'dsh-kb-card', key: 'team' },
            h('div', { className: 'dsh-kb-cardTitle' }, t('teamTitle')),
            h('div', { className: 'dsh-kb-cardMeta' }, t('teamHint')),
            h('div', { className: 'dsh-kb-form' },
              h('div', { className: 'dsh-kb-formRow' },
                h('input', {
                  className: 'dsh-kb-input',
                  style: { flex: '1 1 240px' },
                  placeholder: t('server'),
                  value: serverInput,
                  onChange: (event) => setServerInput(event.target.value),
                }),
              ),
              h('div', { className: 'dsh-kb-formRow' },
                h('input', {
                  className: 'dsh-kb-input',
                  style: { flex: '1 1 240px' },
                  type: 'password',
                  placeholder: t('token'),
                  value: tokenInput,
                  onChange: (event) => setTokenInput(event.target.value),
                }),
                h('input', {
                  className: 'dsh-kb-input',
                  style: { flex: '1 1 200px' },
                  type: 'password',
                  placeholder: t('readToken'),
                  value: readTokenInput,
                  onChange: (event) => setReadTokenInput(event.target.value),
                }),
              ),
              h('div', { className: 'dsh-kb-formRow' },
                h('button', {
                  type: 'button',
                  className: 'dsh-kb-btn',
                  disabled: busy || serverInput.trim() === '' || tokenInput.trim() === '',
                  onClick: () => void runSetting(t('connect'), () => jsonPost('/api/dsh-kb/connect', {
                    server: serverInput.trim(),
                    token: tokenInput.trim(),
                    readToken: readTokenInput.trim(),
                  })),
                }, t('connect')),
                h('button', {
                  type: 'button',
                  className: 'dsh-kb-btn2',
                  disabled: busy || mode !== 'remote',
                  onClick: () => void runSetting(t('disconnect'), () => jsonPost('/api/dsh-kb/disconnect', {})),
                }, t('disconnect')),
                h('span', { className: 'dsh-kb-cardMeta' },
                  t('modeLabel'), ': ',
                  mode === 'remote' ? t('connected') + (server ? ' · ' + server : '') : t('disconnected')),
              ),
            ),
          ),
        )
        children.push(
          h('section', { className: 'dsh-kb-card', key: 'export' },
            h('div', { className: 'dsh-kb-cardTitle' }, t('exportTitle')),
            h('div', { className: 'dsh-kb-cardMeta' }, t('exportHint')),
            h('div', { className: 'dsh-kb-form' },
              h('div', { className: 'dsh-kb-formRow' },
                h('input', {
                  className: 'dsh-kb-input',
                  style: { flex: '1 1 260px' },
                  placeholder: t('exportOut'),
                  value: exportOut,
                  onChange: (event) => setExportOut(event.target.value),
                }),
                h('button', {
                  type: 'button',
                  className: 'dsh-kb-btn',
                  disabled: busy,
                  onClick: () => void runSetting(t('exportDone'), () => jsonPost('/api/dsh-kb/export', { out: exportOut.trim() })),
                }, t('exportBtn')),
              ),
            ),
          ),
        )
      }

      if (detail !== null) {
        children.push(
          h('section', { className: 'dsh-kb-detail', key: 'detail' },
            h('div', { className: 'dsh-kb-detailHead' },
              h('div', { className: 'dsh-kb-cardTitle' },
                (detail.entry?.title ?? detail.entry?.key ?? detail.entry?.id) + ' — ' + t('detailTitle')),
              h('button', {
                type: 'button',
                className: 'dsh-kb-btn2',
                onClick: () => setDetail(null),
              }, t('close')),
            ),
            detail.loading
              ? h('div', { className: 'dsh-kb-cardMeta' }, t('detailLoading'))
              : detail.error
                ? h('div', { className: 'dsh-kb-error' }, detail.error)
                : h('pre', { className: 'dsh-kb-pre' }, detail.text ?? ''),
            detail.warning ? h('div', { className: 'dsh-kb-note' }, detail.warning) : null,
          ),
        )
      }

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
