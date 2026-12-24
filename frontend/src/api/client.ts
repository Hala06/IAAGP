import createClient from 'openapi-fetch'
import type { components, operations, paths } from './schema'
import { ApiError } from './error'
import { demoApi, demoMode } from './demo'

export type Schema = components['schemas']
export type FindingsQuery = NonNullable<operations['list_findings']['parameters']['query']>
const client = createClient<paths>()

export { ApiError, demoMode }

async function request<T>(call: Promise<{ data?: T; error?: Schema['ErrorResponse']; response: Response }>): Promise<T> {
  try {
    const { data, error, response } = await call
    if (data !== undefined && response.ok) return data
    throw new ApiError(error?.error?.message ?? 'The local API returned an unexpected response.', response.status, error?.error?.problems)
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new ApiError('Could not read a response from the local API. Check the backend connection.')
  }
}

const localApi = {
  health: () => request(client.GET('/api/health')),
  meta: () => request(client.GET('/api/meta')),
  summary: () => request(client.GET('/api/summary')),
  runs: () => request(client.GET('/api/runs')),
  run: (run_id: number) => request(client.GET('/api/runs/{run_id}', { params: { path: { run_id } } })),
  findings: (query: FindingsQuery) => request(client.GET('/api/findings', { params: { query } })),
  finding: (finding_id: number) => request(client.GET('/api/findings/{finding_id}', { params: { path: { finding_id } } })),
  history: (finding_id: number) => request(client.GET('/api/findings/{finding_id}/decisions', { params: { path: { finding_id } } })),
  decide: (finding_id: number, body: Schema['DecisionIn']) => request(client.POST('/api/findings/{finding_id}/decisions', { params: { path: { finding_id } }, body })),
  datasets: () => request(client.GET('/api/datasets')),
  importDataset: (name: string, asOf: string) => request(client.POST('/api/datasets/{name}/import', { params: { path: { name } }, body: asOf ? { as_of: asOf } : {} })),
  upload: (staff: File, grants: File, asOf: string) => request(client.POST('/api/runs', {
    // OpenAPI describes binary multipart parts as strings. FormData carries the actual files.
    body: { staff_file: staff.name, grants_file: grants.name, as_of: asOf || undefined },
    bodySerializer: () => {
      const form = new FormData()
      form.append('staff_file', staff)
      form.append('grants_file', grants)
      if (asOf) form.append('as_of', asOf)
      return form
    },
  })),
}

export const api: typeof localApi = demoMode ? demoApi : localApi
