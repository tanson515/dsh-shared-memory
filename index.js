/**
 * dsh-shared-memory — Host half.
 *
 * Registers three tools that drive the bundled shared-memory `kb.py`:
 *   kb_search  — look up active entries before starting work or after an error
 *   kb_get     — read one full entry by id or key
 *   kb_upsert  — write or replace an entry from a frontmatter+markdown draft
 *
 * Also adds a short prompt section describing when to call them, and the
 * owner-authenticated `/api/dsh-kb/*` Fetch routes consumed by the Settings →
 * Memory page. Routes live on DSH's authenticated `/api` channel so the Host
 * Connection admits requests before they reach the plugin.
 *
 * Configuration (the `config` of the row inserted by cordis.patch.yml):
 *   root    — library root; omitted lets kb.py use its own default.
 *   python  — python executable; default `python` on Windows, `python3` elsewhere.
 *
 * Node builtins only; no Harness package imports.
 */

import { execFile } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'dsh-shared-memory'

export const inject = ['tools', 'systemPrompt', 'connection']

const HERE = dirname(fileURLToPath(import.meta.url))
const KB = join(HERE, 'scripts', 'kb.py')
const TIMEOUT_MS = 120_000

function pythonBin(config) {
  if (typeof config?.python === 'string' && config.python.trim() !== '') return config.python.trim()
  return process.platform === 'win32' ? 'python' : 'python3'
}

function rootArgs(config) {
  if (typeof config?.root === 'string' && config.root.trim() !== '') return ['--root', config.root.trim()]
  return []
}

function runKb(config, args, signal) {
  return new Promise((resolve, reject) => {
    execFile(
      pythonBin(config),
      [KB, ...rootArgs(config), ...args],
      { timeout: TIMEOUT_MS, maxBuffer: 8 * 1024 * 1024, windowsHide: true, signal },
      (error, stdout, stderr) => {
        if (error !== null) {
          const code = typeof error.code === 'number' ? error.code : 1
          const detail = String(stderr || error.message || '').trim().slice(0, 800)
          reject(new Error(`shared-memory kb.py ${args[0]} failed (exit ${code}): ${detail}`))
          return
        }
        resolve({ stdout, stderr })
      },
    )
  })
}

async function runKbJson(config, args, signal) {
  const { stdout } = await runKb(config, args, signal)
  return JSON.parse(stdout)
}

function textOf(value) {
  return [{ type: 'text', text: typeof value === 'string' ? value : JSON.stringify(value, null, 2) }]
}

function clampLimit(value) {
  return Number.isFinite(value) ? Math.max(1, Math.floor(value)) : 10
}

function draftTemp(content) {
  const dir = mkdtempSync(join(tmpdir(), 'dsh-kb-'))
  const path = join(dir, 'draft.md')
  writeFileSync(path, content, 'utf8')
  return {
    path,
    cleanup() {
      try {
        rmSync(dir, { recursive: true, force: true })
      } catch {
        // best effort
      }
    },
  }
}

function libraryConfigFile() {
  return process.platform === 'win32'
    ? join(process.env.APPDATA || join(homedir(), 'AppData', 'Roaming'), 'shared-memory', 'config.json')
    : join(homedir(), '.config', 'shared-memory', 'config.json')
}

/** local = 本机多 agent；remote = connect 过团队 HTTP 服务端。显式 root 强制本地。 */
function shareMode(config) {
  if (typeof config?.root === 'string' && config.root.trim() !== '') return { mode: 'local', server: null }
  try {
    const parsed = JSON.parse(readFileSync(libraryConfigFile(), 'utf8'))
    const server = typeof parsed?.server === 'string' ? parsed.server.trim() : ''
    if (server !== '') return { mode: 'remote', server }
  } catch {
    // no library config yet: local mode
  }
  return { mode: 'local', server: null }
}

const MAX_JSON_BODY_BYTES = 2 * 1024 * 1024

async function readJsonBody(request) {
  const length = Number(request.headers.get('content-length') || 0)
  if (Number.isFinite(length) && length > MAX_JSON_BODY_BYTES) {
    throw new Error('request body too large')
  }
  const raw = await request.text()
  if (raw.length > MAX_JSON_BODY_BYTES) {
    throw new Error('request body too large')
  }
  if (raw.trim() === '') return {}
  try {
    return JSON.parse(raw)
  } catch {
    throw new Error('invalid JSON body')
  }
}

/** Merge keys into the shared-memory user config (root / server / token live there). */
function writeLibraryConfig(patch) {
  const path = libraryConfigFile()
  let cfg = {}
  try {
    cfg = JSON.parse(readFileSync(path, 'utf8'))
  } catch {
    // no config yet
  }
  Object.assign(cfg, patch)
  mkdirSync(dirname(path), { recursive: true })
  writeFileSync(path, JSON.stringify(cfg, null, 2) + '\n', 'utf8')
}

function jsonRoute(ctx, method, prefix, routePath, handler) {
  const allowed = method === 'GET' ? ['GET', 'HEAD'] : [method]
  const path = `${prefix}/${routePath}`
  return ctx.effect(
    () =>
      ctx.connection.fetch.register({
        path,
        methods: allowed,
        requestBody: 'buffered',
        async fetch(request) {
          try {
            return Response.json(await handler(request), {
              headers: { 'cache-control': 'no-store' },
            })
          } catch (error) {
            const message = error instanceof Error ? error.message : String(error)
            try {
              ctx.logger.warn(new Error(`dsh-shared-memory: ${path} failed: ${message}`))
            } catch {
              // logging must never break the response
            }
            return Response.json(
              { error: 'request-failed', message },
              { status: 400, headers: { 'cache-control': 'no-store' } },
            )
          }
        },
      }),
    `dsh-shared-memory: ${method} ${path}`,
  )
}

async function getState(config) {
  const stats = await runKbJson(config, ['stats'])
  const recent = await runKbJson(config, ['search', '--json', '--limit', '5'])
  return {
    ...shareMode(config),
    root: stats.root ?? null,
    stats,
    recent: Array.isArray(recent.entries) ? recent.entries : [],
  }
}

export function apply(ctx, config = {}) {
  ctx.effect(
    () =>
      ctx.tools.register({
        name: 'kb_search',
        description:
          'Search the shared experience library before starting a task or after a command fails. Returns active entries (id, title, key, project, type, tags, summary) matching the filters; filters combine with AND, tags use OR.',
        parameters: {
          type: 'object',
          additionalProperties: false,
          properties: {
            project: { type: 'string', description: 'Project name to filter by.' },
            text: { type: 'string', description: 'Keywords searched across title, key, tags and body.' },
            tags: { type: 'string', description: 'Comma-separated tags; OR semantics.' },
            key: { type: 'string', description: 'Exact topic key.' },
            type: {
              type: 'string',
              description: 'Default type (pitfall / decision / command / progress / preference / note) or a library-defined type from taxonomy.md.',
            },
            limit: { type: 'number', description: 'Maximum rows to return (default 10, minimum 1).' },
          },
        },
        output: {
          schema: { type: 'object', additionalProperties: true },
          render: (_args, value) => textOf(value),
        },
        async execute(args, exec) {
          const cli = ['search', '--json', '--limit', String(clampLimit(args.limit))]
          if (args.project) cli.push('--project', args.project)
          if (args.text) cli.push('--text', args.text)
          if (args.tags) cli.push('--tags', args.tags)
          if (args.key) cli.push('--key', args.key)
          if (args.type) cli.push('--type', args.type)
          return await runKbJson(config, cli, exec.signal)
        },
        presentCall: () => ({ card: 'generic', title: 'Search shared experience', kind: 'search' }),
        presentResult: () => ({ card: 'generic', title: 'Shared experience results' }),
      }),
    'dsh-shared-memory: kb_search',
  )

  ctx.effect(
    () =>
      ctx.tools.register({
        name: 'kb_get',
        description:
          'Read one full shared-experience entry by id or key. Superseded entries referenced by the entry are included with their bodies.',
        parameters: {
          type: 'object',
          additionalProperties: false,
          properties: {
            id: { type: 'string', description: 'Entry id such as exp-20261127-001.' },
            key: { type: 'string', description: 'Exact topic key; returns the active entry for it.' },
          },
        },
        output: {
          schema: { type: 'object', additionalProperties: true },
          render: (_args, value) => textOf(value),
        },
        async execute(args, exec) {
          if (!args.id && !args.key) throw new Error('kb_get requires id or key')
          const cli = ['get']
          if (args.id) cli.push('--id', args.id)
          else cli.push('--key', args.key)
          const { stdout, stderr } = await runKb(config, cli, exec.signal)
          return {
            id: args.id ?? null,
            key: args.key ?? null,
            text: stdout.trim(),
            warning: stderr.trim() || null,
          }
        },
        presentCall: (args) => ({
          card: 'generic',
          title: `Read shared entry ${args.id ?? args.key}`,
          kind: 'read',
        }),
        presentResult: () => ({ card: 'generic', title: 'Shared entry' }),
      }),
    'dsh-shared-memory: kb_get',
  )

  ctx.effect(
    () =>
      ctx.tools.register({
        name: 'kb_upsert',
        description:
          'Write or replace a shared-memory entry from a draft: frontmatter (title, project, type, key, tags, verified_at, verified_by) followed by a markdown body. type may be a default type (pitfall / decision / command / progress / preference / note) or a library-defined type from taxonomy.md. The same project+key replaces the previous active entry (unless no_replace). Returns the new id and the replaced ids.',
        parameters: {
          type: 'object',
          additionalProperties: false,
          properties: {
            content: {
              type: 'string',
              description: 'Full draft text: a `---` frontmatter block, then the markdown body.',
            },
            dry_run: { type: 'boolean', description: 'Preview the write and report ids without changing the library.' },
            no_replace: { type: 'boolean', description: 'Keep previous active entries of the same project+key.' },
          },
          required: ['content'],
        },
        output: {
          schema: { type: 'object', additionalProperties: true },
          render: (_args, value) => textOf(value),
        },
        async execute(args, exec) {
          if (typeof args.content !== 'string' || args.content.trim() === '') {
            throw new Error('kb_upsert requires non-empty content')
          }
          const draft = draftTemp(args.content)
          try {
            const cli = ['upsert', '--file', draft.path]
            if (args.dry_run) cli.push('--dry-run')
            if (args.no_replace) cli.push('--no-replace')
            return await runKbJson(config, cli, exec.signal)
          } finally {
            draft.cleanup()
          }
        },
        presentCall: () => ({ card: 'generic', title: 'Write shared experience', kind: 'edit' }),
        presentResult: () => ({ card: 'generic', title: 'Shared experience written' }),
      }),
    'dsh-shared-memory: kb_upsert',
  )

  ctx.effect(
    () => {
      const order = ctx.systemPrompt.getSectionOrder('TOOL_SHARED_MEMORY')
      return ctx.systemPrompt.section({
        name: 'TOOL_SHARED_MEMORY',
        order: Number.isFinite(order) ? order : 950,
        text:
          'A shared experience library is available through the tools kb_search, kb_get and kb_upsert. Before starting a task, call kb_search with the project name and relevant keywords; when a command fails, call kb_search with the error keywords and type "pitfall"; after fixing a bug or making a decision worth reusing, call kb_upsert with a complete draft. Do not paste the whole library into context; search first and read only the entries you need.',
      })
    },
    'dsh-shared-memory: prompt section',
  )

  const api = '/api/dsh-kb'

  jsonRoute(ctx, 'GET', api, 'state', async () => await getState(config))

  jsonRoute(ctx, 'GET', api, 'list', async (request) => {
    const query = new URL(request.url).searchParams
    const cli = ['search', '--json', '--limit', String(clampLimit(Number(query.get('limit') || 500)))]
    if (query.get('project')) cli.push('--project', query.get('project'))
    if (query.get('type')) cli.push('--type', query.get('type'))
    if (query.get('text')) cli.push('--text', query.get('text'))
    if (query.get('key')) cli.push('--key', query.get('key'))
    if (query.get('archived') === '1') cli.push('--include-archived')
    return await runKbJson(config, cli)
  })

  jsonRoute(ctx, 'GET', api, 'entry', async (request) => {
    const query = new URL(request.url).searchParams
    const id = query.get('id')
    const key = query.get('key')
    if (!id && !key) throw new Error('id or key required')
    const cli = ['get']
    if (id) cli.push('--id', id)
    else cli.push('--key', key)
    const { stdout, stderr } = await runKb(config, cli)
    return { id, key, text: stdout.trim(), warning: stderr.trim() || null }
  })

  jsonRoute(ctx, 'POST', api, 'config', async (request) => {
    const body = await readJsonBody(request)
    const root = typeof body.root === 'string' ? body.root.trim() : ''
    if (root === '') {
      // 清空显式 root → 回到 kb.py 默认库（或已连接的团队库）
      const path = libraryConfigFile()
      let cfg = {}
      try {
        cfg = JSON.parse(readFileSync(path, 'utf8'))
      } catch {
        // no config
      }
      delete cfg.root
      mkdirSync(dirname(path), { recursive: true })
      writeFileSync(path, JSON.stringify(cfg, null, 2) + '\n', 'utf8')
      return { root: null, cleared: true }
    }
    const stats = await runKbJson({ ...config, root }, ['stats'])
    writeLibraryConfig({ root })
    return { root: stats.root ?? root, stats }
  })

  jsonRoute(ctx, 'POST', api, 'connect', async (request) => {
    const body = await readJsonBody(request)
    const server = typeof body.server === 'string' ? body.server.trim() : ''
    const token = typeof body.token === 'string' ? body.token.trim() : ''
    if (server === '' || token === '') throw new Error('server and token required')
    const cli = ['connect', '--server', server, '--token', token]
    if (typeof body.readToken === 'string' && body.readToken.trim() !== '') {
      cli.push('--read-token', body.readToken.trim())
    }
    const { stdout } = await runKb(config, cli)
    return JSON.parse(stdout)
  })

  jsonRoute(ctx, 'POST', api, 'disconnect', async () => {
    const { stdout } = await runKb(config, ['disconnect'])
    return JSON.parse(stdout)
  })

  jsonRoute(ctx, 'POST', api, 'export', async (request) => {
    const body = await readJsonBody(request)
    const out = typeof body.out === 'string' && body.out.trim() !== ''
      ? body.out.trim()
      : join(tmpdir(), 'dsh-kb-export-' + Date.now())
    return await runKbJson(config, ['export', '--out', out])
  })
}
