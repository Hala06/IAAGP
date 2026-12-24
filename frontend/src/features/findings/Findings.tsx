import { useQuery } from '@tanstack/react-query'
import { ArrowRight, ChevronLeft, ChevronRight, SlidersHorizontal, X } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { api, demoMode, type FindingsQuery } from '../../api/client'
import { count, Empty, ErrorNotice, Loading, PageTitle, Status } from '../../components/shared'
import { Button } from '../../components/ui/button'

const pageSize = 10
const filterFields = ['run_id', 'status', 'decision', 'reason'] as const

export function Findings() {
  const [params, setParams] = useSearchParams()
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta })
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.runs })
  const rawOffset = Number(params.get('offset'))
  const offset = Number.isSafeInteger(rawOffset) && rawOffset > 0 ? rawOffset : 0
  const runId = params.get('run_id')
  const status = meta.data?.finding_statuses.find(value => value === params.get('status'))
  const decision = meta.data?.decisions.find(value => value === params.get('decision'))
  const reason = meta.data?.finding_reasons.find(value => value.code === params.get('reason'))?.code
  const query: FindingsQuery = {
    run_id: runId && /^-?\d+$/.test(runId) && Number.isSafeInteger(Number(runId)) ? Number(runId) : undefined,
    status, decision, reason, limit: pageSize, offset,
  }
  const findings = useQuery({ queryKey: ['findings', query], queryFn: () => api.findings(query), enabled: meta.isSuccess })
  const page = findings.data
  const active = filterFields.filter(key => params.has(key))
  const filters = [
    { key: 'run_id', title: 'Review run', all: 'All runs', options: runs.data?.map(run => [String(run.id), 'RUN-' + run.id]) },
    { key: 'status', title: 'Review status', all: 'All statuses', options: meta.data?.finding_statuses.map(value => [value, value === 'decided' ? 'Decided' : 'Awaiting decision']) },
    { key: 'decision', title: 'Current outcome', all: 'All outcomes', options: meta.data?.decisions.map(value => [value, value]) },
    { key: 'reason', title: 'Finding reason', all: 'All reasons', options: meta.data?.finding_reasons.map(value => [value.code, value.description]) },
  ]
  function update(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (key !== 'offset') next.delete('offset')
    setParams(next)
  }
  return <>
    <PageTitle title="Findings" description="Investigate flagged access grants and track reviewer recommendations." />
    <section className="panel filter-panel" aria-label="Findings filters">
      <div className="filter-heading"><SlidersHorizontal size={17} /><strong>Filters</strong>{active.length > 0 && <Button variant="ghost" onClick={() => setParams({})}>Reset filters</Button>}</div>
      <div className="filters">{filters.map(({ key, title, all, options }) => {
        const current = params.get(key) ?? ''
        return <label key={key}>{title}<select aria-label={title} value={current} onChange={event => update(key, event.target.value)}>
          <option value="">{all}</option>
          {current && !options?.some(([value]) => value === current) && <option value={current}>{current}</option>}
          {options?.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></label>
      })}</div>
      {active.length > 0 && <div className="filter-chips">{active.map(key => {
        const filter = filters.find(item => item.key === key)
        const value = params.get(key)
        return <Button key={key} variant="ghost" onClick={() => update(key, '')} aria-label={'Remove ' + filter?.title + ' filter'}>{filter?.options?.find(([option]) => option === value)?.[1] ?? value}<X size={13} /></Button>
      })}</div>}
      {runs.isError && <ErrorNotice error={runs.error} retry={() => void runs.refetch()} />}
    </section>
    {meta.isError ? <ErrorNotice error={meta.error} retry={() => void meta.refetch()} /> : findings.isPending ? <Loading label="Loading findings" /> :
      findings.isError ? <ErrorNotice error={findings.error} retry={() => void findings.refetch()} /> : page && <>
        <div className="results-label" aria-live="polite"><strong>{count(page.total)}</strong> {page.total === 1 ? 'finding' : 'findings'}</div>
        {page.items.length ? <div className="table-frame" tabIndex={0} role="region" aria-label="Scrollable findings table"><table className="findings-table" role="table">
          <caption className="sr-only">Review findings</caption>
          <thead role="rowgroup"><tr role="row"><th role="columnheader">Finding</th><th role="columnheader">Account</th><th role="columnheader">Access</th><th role="columnheader">Reasons</th><th role="columnheader">Run</th><th role="columnheader">Status</th><th role="columnheader">Current outcome</th><th role="columnheader"><span className="sr-only">Details</span></th></tr></thead>
          <tbody role="rowgroup">{page.items.map(finding => <tr role="row" key={finding.id}>
            <td role="cell" data-label="Finding"><Link className="mono text-link" to={'/findings/' + finding.id}>F-{finding.id}</Link></td>
            <td role="cell" data-label="Account" className="account-cell mono">{finding.account || '—'}</td><td role="cell" data-label="Access">{finding.access || '—'}</td>
            <td role="cell" data-label="Reasons"><ul className="reason-list">{finding.reasons.map((value, index) => <li key={index}>{value}</li>)}</ul></td>
            <td role="cell" data-label="Run"><Link className="text-link mono" to={'/reviews/' + finding.run_id}>RUN-{finding.run_id}</Link></td>
            <td role="cell" data-label="Status"><Status decided={finding.latest_decision !== null} /></td><td role="cell" data-label="Current outcome">{finding.latest_decision ?? '—'}</td>
            <td role="cell"><Button className="icon-button" variant="ghost" asChild><Link to={'/findings/' + finding.id} aria-label={'Open finding ' + finding.id}><ArrowRight size={17} /></Link></Button></td>
          </tr>)}</tbody>
        </table></div> : <Empty title={page.total ? 'This page has no findings' : active.length ? 'No matching findings' : 'No findings available'}
          action={page.total ? <Button onClick={() => update('offset', '')}>Back to first page</Button> : active.length ? <Button onClick={() => setParams({})}>Clear filters</Button> : <Button asChild><Link to="/imports">{demoMode ? 'Synthetic inputs' : 'Go to Import Centre'}</Link></Button>}>
          {page.total ? 'Earlier pages still contain matches.' : active.length ? 'Change or remove a filter to widen the results.' : 'Findings appear when an imported grant matches a review rule.'}</Empty>}
        {(page.total > 0 || offset > 0) && <nav className="pagination" aria-label="Findings pages">
          <span>{page.items.length ? count(offset + 1) + '–' + count(offset + page.items.length) + ' of ' + count(page.total) : '0 results on this page'}</span>
          <div className="actions"><Button disabled={!offset} onClick={() => update('offset', offset <= pageSize ? '' : String(offset - pageSize))}><ChevronLeft size={16} /> Previous</Button>
          <Button disabled={offset + pageSize >= page.total} onClick={() => update('offset', String(offset + pageSize))}>Next <ChevronRight size={16} /></Button></div>
        </nav>}
      </>}
  </>
}
