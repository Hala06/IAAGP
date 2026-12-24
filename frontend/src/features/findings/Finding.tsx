import * as Dialog from '@radix-ui/react-dialog'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ChevronDown, ClipboardCheck, FileCode2, UserRound, X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, ApiError, demoMode, type Schema } from '../../api/client'
import { Empty, ErrorNotice, Loading, PageTitle, Panel, Status, TextLink, utc } from '../../components/shared'
import { Button } from '../../components/ui/button'
import { Timeline } from '../decision-history/History'

function EvidenceRow({ title, row, fields }: { title: string; row: Record<string, unknown> | null; fields: string[] }) {
  return <div className="evidence-block"><h3>{title}</h3>{row === null ? <p className="panel-copy">No matching owner record · <code>null</code></p> :
    <dl className="evidence-values">{Array.from(new Set([...fields, ...Object.keys(row)])).map(field => {
      const value = row[field]
      const text = typeof value === 'string' ? '"' + value + '"' : JSON.stringify(value)
      return <div key={field}><dt className="mono">{field}</dt><dd>
        {value === undefined ? <span className="muted">Missing field</span> :
          value === null ? <code className="muted">null</code> :
          value === '' ? <><code>""</code> <span className="muted">Empty string</span></> : <code>{text}</code>}
      </dd></div>
    })}</dl>}
  </div>
}

type Attempt = { baseline: number; body: Schema['DecisionIn'] }
const attemptKey = (id: number) => 'iaagp-pending-decision-' + id

function readAttempt(id: number): Attempt | null {
  try {
    const stored = sessionStorage.getItem(attemptKey(id))
    return stored ? JSON.parse(stored) as Attempt : null
  } catch { return null }
}

function DecisionForm({ finding }: { finding: Schema['FindingDetail'] }) {
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta })
  const cache = useQueryClient()
  const [body, setBody] = useState<Schema['DecisionIn']>({ account: finding.account, decision: '', reviewer: '', rationale: '' })
  const [pending, setPending] = useState<'saving' | 'reconciling' | null>(null)
  const [confirm, setConfirm] = useState(false)
  const [attempt, setAttempt] = useState(() => demoMode ? null : readAttempt(finding.id))
  const [error, setError] = useState<Error | null>(null)
  const [notice, setNotice] = useState<{ title: string; message: string } | null>(null)
  const lock = useRef(false)
  const reviewButton = useRef<HTMLButtonElement>(null)
  const cancelButton = useRef<HTMLButtonElement>(null)
  const feedback = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!pending && (error || notice)) feedback.current?.focus()
  }, [error, notice, pending])

  function saveAttempt(value: Attempt | null) {
    setAttempt(value)
    if (demoMode) return
    try {
      if (value) sessionStorage.setItem(attemptKey(finding.id), JSON.stringify(value))
      else sessionStorage.removeItem(attemptKey(finding.id))
    } catch { /* The in-memory lock still protects the current form. */ }
  }
  async function refresh() {
    await Promise.all([
      cache.invalidateQueries({ queryKey: ['finding', finding.id] }),
      cache.invalidateQueries({ queryKey: ['history', finding.id] }),
      cache.invalidateQueries({ queryKey: ['findings'] }),
      cache.invalidateQueries({ queryKey: ['summary'] }),
      cache.invalidateQueries({ queryKey: ['runs'] }),
      cache.invalidateQueries({ queryKey: ['run', finding.run_id] }),
    ])
  }
  async function reconcile() {
    if (!attempt || lock.current) return
    lock.current = true
    setPending('reconciling')
    try {
      const history = await api.history(finding.id)
      const submitted = attempt.body
      const found = history.decisions.some(item => item.sequence > attempt.baseline &&
        item.decision === submitted.decision && item.reviewer_self_reported === submitted.reviewer.trim() &&
        item.rationale === submitted.rationale.trim())
      cache.setQueryData(['history', finding.id], history)
      await refresh()
      saveAttempt(null)
      setError(null)
      setNotice({ title: 'Decision history checked', message: found ? 'The decision is present in the stored history. Access permissions were unchanged.' :
        'No matching decision appeared in the refreshed history. Review the timeline before submitting again.' })
      if (found) setBody(previous => ({ ...previous, decision: '', rationale: '' }))
    } catch (failure) {
      setError(failure instanceof Error ? failure : new Error('Could not read the stored decision history.'))
    } finally {
      lock.current = false
      setPending(null)
    }
  }
  function review(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setNotice(null)
    if (!body.account.trim() || !body.reviewer.trim() || !body.rationale.trim() || !body.decision) {
      setError(new Error('Account, recommendation, reviewer name, and rationale are required.'))
    } else setConfirm(true)
  }
  async function submit() {
    if (lock.current || attempt) return
    lock.current = true
    setPending('saving')
    setConfirm(false)
    saveAttempt({ baseline: finding.decisions.length, body })
    try {
      const saved = await api.decide(finding.id, body)
      saveAttempt(null)
      setNotice({ title: 'Decision recorded', message: saved.notice })
      setBody(previous => ({ ...previous, decision: '', rationale: '' }))
      await refresh()
    } catch (failure) {
      if (failure instanceof ApiError && failure.status > 0 && failure.status < 500) saveAttempt(null)
      setError(failure instanceof Error ? failure : new Error('Could not submit the decision.'))
    } finally {
      lock.current = false
      setPending(null)
    }
  }

  return <Panel title="Record a decision" className="decision-panel" aside={<ClipboardCheck size={19} />}>
    <p className="panel-copy">IAAGP records your recommendation in the decision history. It leaves permissions in every source system untouched.</p>
    {pending && <p className="inline-loading" role="status">{pending === 'saving' ? 'Saving decision…' : 'Checking the decision outcome…'}</p>}
    {(notice || error) && <div className="decision-feedback" ref={feedback} tabIndex={-1}>
      {notice && <div className="notice success" role="status"><CheckCircle2 size={18} aria-hidden="true" /><div><strong>{notice.title}</strong><p>{notice.message}</p></div></div>}
      {error && <ErrorNotice error={error} />}
    </div>}
    {attempt && !pending && <div className="notice warning" role="status"><div><strong>Check the stored history</strong><p>The submission outcome could not be confirmed. Refresh the decision history before submitting again.</p><Button onClick={() => void reconcile()}>Check stored history</Button></div></div>}
    {meta.isPending && <p className="inline-loading" role="status">Loading decision options…</p>}
    {meta.isError && <ErrorNotice error={meta.error} retry={() => void meta.refetch()} />}
    <form onSubmit={review}>
      <fieldset disabled={!!pending || !!attempt || !meta.data}>
        <label>Account confirmation<input className="mono" required value={body.account} onChange={event => setBody({ ...body, account: event.target.value })} /></label>
        <label>Recommendation<select aria-label="Recommendation" required value={body.decision} onChange={event => setBody({ ...body, decision: event.target.value })}>
          <option value="">Select a decision</option>{meta.data?.decisions.map(value => <option key={value}>{value}</option>)}
        </select></label>
        <label>Reviewer name<input aria-label="Reviewer name" aria-describedby="reviewer-disclosure" required maxLength={100} value={body.reviewer} onChange={event => setBody({ ...body, reviewer: event.target.value })} /><small id="reviewer-disclosure">Self-reported and unverified.</small></label>
        <label>Rationale<textarea required rows={4} maxLength={2000} value={body.rationale} onChange={event => setBody({ ...body, rationale: event.target.value })} /></label>
        <Button ref={reviewButton} variant="primary" type="submit" aria-haspopup="dialog">Review decision</Button>
      </fieldset>
    </form>
    <Dialog.Root open={confirm} onOpenChange={setConfirm}>
      <Dialog.Portal><Dialog.Overlay className="overlay" /><Dialog.Content className="dialog"
        onOpenAutoFocus={event => { event.preventDefault(); cancelButton.current?.focus() }}
        onCloseAutoFocus={event => {
          event.preventDefault()
          if (!lock.current) reviewButton.current?.focus()
        }}>
        <Dialog.Title>Confirm decision</Dialog.Title><Dialog.Description>Confirm the account and recommendation. IAAGP records the decision and leaves source permissions untouched.</Dialog.Description>
        <Dialog.Close asChild><Button variant="ghost" className="icon-button dialog-close" aria-label="Close confirmation"><X size={18} /></Button></Dialog.Close>
        <dl className="facts"><div><dt>Finding account</dt><dd className="mono">{finding.account}</dd></div><div><dt>Account confirmation</dt><dd className="mono">{body.account}</dd></div><div><dt>Recommendation</dt><dd>{body.decision}</dd></div></dl>
        <div className="actions"><Dialog.Close asChild><Button ref={cancelButton}>Cancel</Button></Dialog.Close><Button variant="primary" disabled={!!pending} onClick={() => void submit()}>Record decision</Button></div>
      </Dialog.Content></Dialog.Portal>
    </Dialog.Root>
  </Panel>
}

export function Finding() {
  const id = Number(useParams().findingId)
  const valid = Number.isSafeInteger(id) && id > 0
  const detail = useQuery({ queryKey: ['finding', id], queryFn: () => api.finding(id), enabled: valid })
  const finding = detail.data
  const back = <Button asChild><Link to="/findings">Back to Findings</Link></Button>
  return <>
    <PageTitle title={valid ? 'Finding F-' + id : 'Finding unavailable'} description="Inspect the original evidence before recording a recommendation." crumbs={ [['Findings', '/findings']] }
      actions={finding && <Status decided={finding.latest_decision !== null} />} />
    {!valid ? <Empty title="Invalid finding ID" action={back}>Choose a finding to investigate.</Empty> : detail.isPending ? <Loading label="Loading finding and evidence" /> :
      detail.isError ? <ErrorNotice error={detail.error} missing={back} retry={() => void detail.refetch()} /> : finding && <>
        <section className="panel account-hero"><div className="tile-icon"><UserRound size={23} /></div>
          <div><span className="muted">Grant account</span><h2 className="mono">{finding.account || 'Missing account'}</h2></div>
          <dl className="facts"><div><dt>Access</dt><dd>{finding.access || 'Missing'}</dd></div><div><dt>Source review</dt><dd><TextLink to={'/reviews/' + finding.run_id}>RUN-{finding.run_id}</TextLink></dd></div><div><dt>Review date</dt><dd>{finding.review_date}</dd></div><div><dt>CSV record</dt><dd>{finding.record}</dd></div></dl>
        </section>
        <div className="investigation-grid">
          <div className="stack investigation-evidence">
            <Panel title="Finding reasons"><ul className="investigation-reasons">{finding.reasons.map((reason, index) => <li key={index}><span />{reason}</li>)}</ul></Panel>
            <Panel title="Original evidence" aside={<FileCode2 size={19} />}>
              <div className="evidence-grid">
                <EvidenceRow title="Grant record" row={finding.evidence.grant} fields={['id', 'access', 'expires']} />
                <EvidenceRow title="Owner record" row={finding.evidence.owner} fields={['id', 'status', 'role']} />
              </div>
              <div className="evidence-sources"><span className="mono">{finding.staff_file} · {finding.grants_file}</span>{!demoMode && <span>Imported {utc(finding.imported_at_utc)}</span>}</div>
              <details className="raw"><summary><ChevronDown size={16} /> View raw JSON</summary><div className="raw-content"><pre>{JSON.stringify(finding.evidence, null, 2)}</pre></div></details>
            </Panel>
          </div>
          <DecisionForm finding={finding} />
          <Panel className="investigation-history" title={'Decision history (' + finding.decisions.length + ')'} aside={<TextLink to={'/findings/' + id + '/decisions'}>Full history</TextLink>}><Timeline decisions={finding.decisions} /></Panel>
        </div>
      </>}
  </>
}
