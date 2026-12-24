import { useQuery } from '@tanstack/react-query'
import { ArrowRight, ArrowUpRight, ClipboardList, Clock3, FileSpreadsheet, KeyRound, ScanSearch, Upload } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Link, useNavigate } from 'react-router'
import { api, demoMode, type Schema } from '../../api/client'
import { count, Empty, ErrorNotice, findingsLink, Loading, PageTitle, Panel, percent, TextLink, utc } from '../../components/shared'
import { Button } from '../../components/ui/button'

export function Breakdowns({ data, run }: { data: Schema['Summary'] | Schema['RunDetail']; run?: number }) {
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta })
  const navigate = useNavigate()
  const reduced = useReducedMotion()
  const scope: Record<string, number> = run === undefined ? {} : { run_id: run }
  const reasons = (meta.data?.finding_reasons ?? []).map(({ code, description }) => ({
    code, description, value: data.findings_by_reason_code[code],
  }))
  return <div className="split breakdowns">
    <Panel title="Findings by reason">
      <p className="panel-copy">A finding can have more than one reason.</p>
      {meta.isError ? <ErrorNotice error={meta.error} retry={() => void meta.refetch()} /> : meta.isPending ? <Loading /> :
        <div className="reason-chart">
          <div className="reason-labels" aria-label="Finding reasons and counts">{reasons.map(({ code, description, value }) => <Link key={code} to={findingsLink({ ...scope, reason: code })} aria-label={description + ', ' + count(value) + (value === 1 ? ' finding' : ' findings')}>
            <span>{description}</span><strong>{count(value)}</strong>
          </Link>)}</div>
          <div aria-hidden="true" className="chart-plot"><ResponsiveContainer width="100%" height={176} initialDimension={{ width: 240, height: 176 }}>
            <BarChart data={reasons} layout="vertical" margin={{ left: 0, right: 6 }} accessibilityLayer={false}>
              <XAxis type="number" hide domain={[0, Math.max(1, ...reasons.map(reason => reason.value))]} />
              <YAxis type="category" dataKey="description" hide />
              <Tooltip cursor={{ fill: 'var(--elevated)' }} contentStyle={{ background: 'var(--elevated)', border: '1px solid var(--border)', borderRadius: 8 }} itemStyle={{ color: 'var(--accent)' }} />
              <Bar name="Findings" dataKey="value" fill="var(--accent)" radius={[0, 5, 5, 0]} barSize={13} isAnimationActive={!reduced}
                onClick={entry => { const reason = reasons.find(item => item.description === entry.payload.description); if (reason) void navigate(findingsLink({ ...scope, reason: reason.code })) }} />
            </BarChart>
          </ResponsiveContainer></div>
        </div>}
    </Panel>
    <Panel title="Current outcomes" className="outcomes-panel">
      <p className="panel-copy">Each decided finding is counted under its latest recommendation.</p>
      <ul className="decision-breakdown">{Object.entries(data.findings_by_latest_decision).map(([decision, value], index) => <li key={decision}>
        <Link to={findingsLink({ ...scope, decision })}><span className={'category-dot category-' + index} /><span>{decision}</span><strong>{count(value)}</strong><ArrowUpRight size={14} /></Link>
      </li>)}</ul>
    </Panel>
  </div>
}

export function Dashboard() {
  const summary = useQuery({ queryKey: ['summary'], queryFn: api.summary })
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.runs })
  const reduced = useReducedMotion()
  const data = summary.data
  return <>
    <PageTitle title="Overview" description="Review synthetic access grants and see where decisions are still needed." actions={data?.runs ? <>
      <Button asChild><Link to="/findings">View findings <ArrowRight size={16} /></Link></Button>
      <Button variant="primary" asChild><Link to="/imports">{demoMode ? <><FileSpreadsheet size={16} /> Synthetic inputs</> : <><Upload size={16} /> Import dataset</>}</Link></Button>
    </> : undefined} />
    {summary.isPending && <Loading label="Loading review summary" layout="metrics" />}
    {summary.isError && <ErrorNotice error={summary.error} retry={() => void summary.refetch()} />}
    {data && !data.runs && <Empty title="Start your first access review" action={<Button asChild variant="primary"><Link to="/imports"><Upload size={16} /> Import synthetic data</Link></Button>}>Start with the Sample dataset in Import Centre. Its fictional staff and grants give you a review run with findings to investigate.</Empty>}
    {data && data.runs > 0 && <>
      <div className="metrics">{[
        { label: 'Review runs', value: data.runs, Icon: ClipboardList, to: '/reviews' },
        { label: 'Grants reviewed', value: data.grants_reviewed, Icon: KeyRound, to: '/reviews' },
        { label: 'Total findings', value: data.findings, Icon: ScanSearch, to: '/findings' },
        { label: 'Awaiting decision', value: data.undecided, Icon: Clock3, to: findingsLink({ status: 'undecided' }) },
      ].map(({ label, value, Icon, to }) => <Link className="metric" key={label} to={to}><span className="metric-top"><span className="tile-icon"><Icon size={18} /></span><ArrowUpRight size={16} /></span>
        <motion.strong key={value} initial={reduced ? false : { opacity: 0.6 }} animate={{ opacity: 1 }} transition={{ duration: 0.2 }}>{count(value)}</motion.strong><span>{label}</span></Link>)}</div>
      <div className="split dashboard-main">
        <Panel title="Findings with a decision" className="completion-panel">
          <div className="completion">
            <div className="completion-ring" aria-hidden="true" style={{ background: 'conic-gradient(var(--accent) ' + (data.findings ? data.decided / data.findings * 100 : 0) + '%, var(--track) 0)' }}>
              <strong>{data.findings ? percent(data.decided, data.findings) + '%' : '—'}</strong>
            </div>
            <div className="completion-detail">
              <TextLink to={findingsLink({ status: 'decided' })}>{count(data.decided)} of {count(data.findings)} findings decided</TextLink>
              <p>{count(data.decisions_recorded)} {data.decisions_recorded === 1 ? 'decision' : 'decisions'} recorded</p>
              <p className={data.findings ? "sr-only" : undefined}>{data.findings ? percent(data.decided, data.findings) + "% complete" : "No findings in imported runs"}</p>
            </div>
          </div>
        </Panel>
        {data.latest_run && <Panel title={demoMode ? "Bundled sample review" : "Latest imported review"} className="latest-panel" aside={<TextLink to={'/reviews/' + data.latest_run.id}>Open run</TextLink>}>
          <div className="latest-run"><strong className="mono">RUN-{data.latest_run.id}</strong><span className="muted">Review date {data.latest_run.review_date}</span></div>
          <p className="source-line mono">{data.latest_run.grants_file}</p>
          {!demoMode && <p className="muted">Imported <time dateTime={data.latest_run.imported_at_utc}>{utc(data.latest_run.imported_at_utc)}</time></p>}
        </Panel>}
      </div>
      <Breakdowns data={data} />
      <Panel title="Recent review runs" className="recent-panel" aside={<TextLink to="/reviews">All reviews</TextLink>}>
        {runs.isPending && <Loading />}
        {runs.isError && <ErrorNotice error={runs.error} retry={() => void runs.refetch()} />}
        {runs.data && <div className="recent-list">{runs.data.slice(0, 4).map(run => <Link key={run.id} to={'/reviews/' + run.id}>
          <span className="tile-icon"><ClipboardList size={17} /></span><span><strong className="mono">RUN-{run.id}</strong><small>{run.review_date}</small></span>
          <span>{count(run.grants_reviewed)} grants</span><span>{count(run.findings)} findings</span><ArrowRight size={16} />
        </Link>)}</div>}
      </Panel>
    </>}
  </>
}
