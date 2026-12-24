import type { FindingsQuery, Schema } from './client'
import { ApiError } from './error'
import { sample } from './sample'

export const demoMode = import.meta.env.MODE === 'demo'
const storageKey = 'iaagp.synthetic.v1'
const meta: Schema['Meta'] = structuredClone(sample.meta)
const rows: Schema['Finding'][] = structuredClone(sample.rows)
const details: Schema['FindingDetail'][] = structuredClone(sample.details)
const run: Schema['RunDetail'] = structuredClone(sample.run)
type History = Record<number, Schema['Decision'][]>

function readHistory(): History {
  try {
    return JSON.parse(sessionStorage.getItem(storageKey) ?? '{}') as History
  } catch {
    throw new ApiError('Browser storage is unavailable. Allow session storage or reset the demo.', 422)
  }
}

export function resetDemo() {
  sessionStorage.removeItem(storageKey)
}

function finding(id: number) {
  const detail = details.find(item => item.id === id)
  if (!detail) throw new ApiError('No finding with ID ' + id, 404)
  const decisions = readHistory()[id] ?? []
  return { ...detail, decisions, latest_decision: decisions.at(-1)?.decision ?? null }
}

function findings() {
  const stored = readHistory()
  return rows.map(row => {
    const decisions = stored[row.id] ?? []
    return { ...row, decision_count: decisions.length, latest_decision: decisions.at(-1)?.decision ?? null }
  })
}

function review() {
  const items = findings()
  const outcomes = Object.fromEntries(meta.decisions.map(value => [value, 0]))
  let decided = 0
  for (const item of items) {
    if (item.latest_decision) {
      decided++
      outcomes[item.latest_decision]++
    }
  }
  return { ...run, decided, undecided: items.length - decided, findings_by_latest_decision: outcomes }
}

async function unavailable(): Promise<never> {
  throw new ApiError('CSV imports are available in the local FastAPI version.', 400)
}

export const demoApi = {
  health: async () => ({ status: 'ok', database: 'Browser session', database_exists: false }),
  meta: async () => meta,
  runs: async () => [review()],
  run: async (id: number) => {
    if (id !== run.id) throw new ApiError('No review run with ID ' + id, 404)
    return review()
  },
  summary: async () => {
    const latest_run = review()
    const decisions_recorded = findings().reduce((sum, item) => sum + item.decision_count, 0)
    return { ...latest_run, runs: 1, latest_run, decisions_recorded }
  },
  findings: async (query: FindingsQuery) => {
    const limit = query.limit ?? 100
    const offset = query.offset ?? 0
    const matches = findings().filter(item =>
      (query.run_id == null || item.run_id === query.run_id) &&
      (!query.status || query.status === (item.latest_decision ? 'decided' : 'undecided')) &&
      (!query.decision || item.latest_decision === query.decision) &&
      (!query.reason || item.reason_codes.includes(query.reason)))
    return { total: matches.length, offset, limit, items: matches.slice(offset, offset + limit) }
  },
  finding: async (id: number) => finding(id),
  history: async (id: number) => {
    const { account, decisions } = finding(id)
    return { finding_id: id, account, decisions }
  },
  decide: async (id: number, body: Schema['DecisionIn']) => {
    const { account, decisions } = finding(id)
    if (account !== body.account.trim()) throw new ApiError('Account mismatch. Check the grant account and try again.', 409)
    const outcome = meta.decisions.find(value => value === body.decision)
    if (!outcome || !body.reviewer.trim() || !body.rationale.trim()) throw new ApiError('Complete all decision fields.', 422)
    const decision: Schema['Decision'] = {
      sequence: decisions.length + 1,
      decision: outcome,
      reviewer_self_reported: body.reviewer.trim(),
      reviewer_verified: false,
      rationale: body.rationale.trim(),
      decided_at_utc: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
    }
    const history = readHistory()
    history[id] = [...decisions, decision]
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(history))
    } catch {
      throw new ApiError('The browser could not save your decision. Check session storage and try again.', 422)
    }
    return { finding_id: id, account, decision, history_length: history[id].length,
      notice: 'Saved in this browser tab. IAAGP leaves source permissions untouched.' }
  },
  datasets: unavailable,
  importDataset: unavailable,
  upload: unavailable,
}
