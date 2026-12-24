import { useQuery } from '@tanstack/react-query'
import { ArrowRight, FileSpreadsheet, Upload } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { api, demoMode } from '../../api/client'
import { count, Empty, ErrorNotice, findingsLink, Loading, PageTitle, Panel, Progress, utc } from '../../components/shared'
import { Button } from '../../components/ui/button'
import { Breakdowns } from '../dashboard/Dashboard'

export function Reviews() {
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.runs })
  return <>
    <PageTitle title="Access Reviews" description={demoMode ? "Explore the bundled synthetic review and your browser decisions." : "Review runs, source files, and decision progress."} actions={<Button variant="primary" asChild><Link to="/imports">{demoMode ? <><FileSpreadsheet size={16} /> Synthetic inputs</> : <><Upload size={16} /> Import dataset</>}</Link></Button>} />
    {runs.isPending && <Loading label="Loading review runs" />}
    {runs.isError && <ErrorNotice error={runs.error} retry={() => void runs.refetch()} />}
    {runs.data && (runs.data.length ? <div className="table-frame" tabIndex={0} role="region" aria-label="Review runs"><table className="reviews-table" role="table">
      <caption className="sr-only">Access review runs</caption>
      <thead role="rowgroup"><tr role="row"><th role="columnheader">Run</th><th role="columnheader">Review date</th><th role="columnheader">Imported at</th><th role="columnheader">Sources</th><th role="columnheader">Grants</th><th role="columnheader">Findings</th><th role="columnheader">Decision progress</th><th role="columnheader"><span className="sr-only">Details</span></th></tr></thead>
      <tbody role="rowgroup">{runs.data.map(run => <tr role="row" key={run.id}>
        <td role="cell" data-label="Run"><Link className="mono text-link" to={'/reviews/' + run.id}>RUN-{run.id}</Link></td><td role="cell" data-label="Review date"><time dateTime={run.review_date}>{run.review_date}</time></td><td role="cell" data-label="Imported at"><time dateTime={run.imported_at_utc}>{utc(run.imported_at_utc)}</time></td>
        <td role="cell" data-label="Sources" className="source-cell mono">{run.staff_file}<br />{run.grants_file}</td><td role="cell" data-label="Grants">{count(run.grants_reviewed)}</td><td role="cell" data-label="Findings">{count(run.findings)}</td><td role="cell" data-label="Decision progress"><Progress decided={run.decided} findings={run.findings} /></td>
        <td role="cell"><Button className="icon-button" variant="ghost" asChild><Link to={'/reviews/' + run.id} aria-label={'Open run ' + run.id}><ArrowRight size={17} /></Link></Button></td>
      </tr>)}</tbody>
    </table></div> : <Empty title="No review runs" action={<Button asChild><Link to="/imports">Go to Import Centre</Link></Button>}>Import synthetic staff and grant files to create a review.</Empty>)}
  </>
}

export function Review() {
  const id = Number(useParams().runId)
  const valid = Number.isSafeInteger(id) && id > 0
  const review = useQuery({ queryKey: ['run', id], queryFn: () => api.run(id), enabled: valid })
  const run = review.data
  const back = <Button asChild><Link to="/reviews">Back to Access Reviews</Link></Button>
  return <>
    <PageTitle title={valid ? 'Review RUN-' + id : 'Review unavailable'} description={run && (demoMode ? 'Bundled synthetic review' : 'Imported ' + utc(run.imported_at_utc))} crumbs={ [['Access Reviews', '/reviews']] } actions={run && <Button variant="primary" asChild><Link to={findingsLink({ run_id: run.id })}>View run findings <ArrowRight size={16} /></Link></Button>} />
    {!valid ? <Empty title="Invalid review ID" action={back}>Choose a saved review run.</Empty> : review.isPending ? <Loading label="Loading review and source information" /> :
      review.isError ? <ErrorNotice error={review.error} missing={back} retry={() => void review.refetch()} /> : run && <>
        <div className="split">
          <Panel title="Review summary"><dl className="facts"><div><dt>Review date</dt><dd>{run.review_date}</dd></div><div><dt>Grants reviewed</dt><dd>{count(run.grants_reviewed)}</dd></div><div><dt>Findings</dt><dd>{count(run.findings)}</dd></div></dl><Progress decided={run.decided} findings={run.findings} />{!run.findings && <p className="panel-copy">No grants triggered a finding in this review.</p>}</Panel>
          <Panel title="Source files"><dl className="facts"><div><dt>Staff CSV</dt><dd className="mono">{run.staff_file}</dd></div><div><dt>Grants CSV</dt><dd className="mono">{run.grants_file}</dd></div></dl><p className="panel-copy">Original grant evidence is available on findings.</p></Panel>
        </div>
        {run.findings > 0 && <Breakdowns data={run} run={run.id} />}
      </>}
  </>
}
