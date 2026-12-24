import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { api, type Schema } from '../../api/client'
import { Empty, ErrorNotice, Loading, PageTitle, Panel, utc } from '../../components/shared'
import { Button } from '../../components/ui/button'

export function Timeline({ decisions }: { decisions: Schema['Decision'][] }) {
  return !decisions.length ? <p className="panel-copy timeline-empty">No decisions recorded yet. Use the finding’s decision form to add the first recommendation.</p> : <ol className="timeline">
    {decisions.map(item => <li key={item.sequence}>
      <div className="timeline-sequence mono" aria-label={'Decision ' + item.sequence}>{String(item.sequence).padStart(2, '0')}</div>
      <div className="timeline-card"><div className="timeline-heading"><strong>{item.decision}</strong><time dateTime={item.decided_at_utc}>{utc(item.decided_at_utc)}</time></div>
        <p className="reviewer-label">{item.reviewer_self_reported} <span>· Self-reported, unverified</span></p><p className="rationale">{item.rationale}</p>
      </div>
    </li>)}
  </ol>
}

export function History() {
  const id = Number(useParams().findingId)
  const valid = Number.isSafeInteger(id) && id > 0
  const history = useQuery({ queryKey: ['history', id], queryFn: () => api.history(id), enabled: valid })
  const back = <Button asChild><Link to="/findings">Back to Findings</Link></Button>
  return <>
    <PageTitle title="Decision History" description={history.data && 'F-' + id + ' · ' + history.data.account}
      crumbs={valid ? [['Findings', '/findings'], ['F-' + id, '/findings/' + id]] : [['Findings', '/findings']]}
      actions={valid && <Button asChild><Link to={'/findings/' + id}>Open finding</Link></Button>} />
    {!valid ? <Empty title="Invalid finding ID" action={back}>Choose a finding to see its decision history.</Empty> : history.isPending ? <Loading label="Loading decision history" /> :
      history.isError ? <ErrorNotice error={history.error} missing={back} retry={() => void history.refetch()} /> :
      <Panel title="Decision timeline" aside={<span className="muted">Oldest first</span>}><Timeline decisions={history.data.decisions} /></Panel>}
  </>
}
