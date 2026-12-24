import { AlertCircle, ArrowUpRight, ChevronRight, Files } from 'lucide-react'
import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import { ApiError, type Schema } from '../api/client'
import { Button } from './ui/button'

export const count = (value: number) => new Intl.NumberFormat('en').format(value)
export const percent = (decided: number, total: number) => total ? Math.round(decided / total * 100) : 0
export const utc = (value: string) => value.replace('T', ' ').replace('Z', ' UTC')
export const findingsLink = (query: Record<string, string | number> = {}) => {
  const params = new URLSearchParams(Object.entries(query).map(([key, value]) => [key, String(value)]))
  return params.size ? '/findings?' + params : '/findings'
}

export function PageTitle({ title, description, actions, crumbs }: {
  title: string; description?: string; actions?: ReactNode; crumbs?: [string, string][]
}) {
  return <header className="page-header">
    {crumbs && <nav aria-label="Breadcrumb" className="breadcrumbs">{crumbs.map(([label, to]) =>
      <span key={to}><Link to={to}>{label}</Link><ChevronRight size={13} /></span>)}<span aria-current="page">{title}</span></nav>}
    <div className="page-heading"><div><h1 tabIndex={-1}>{title}</h1>{description && <p>{description}</p>}</div>{actions && <div className="actions">{actions}</div>}</div>
  </header>
}

export function Panel({ title, aside, children, className = '' }: {
  title: string; aside?: ReactNode; children: ReactNode; className?: string
}) {
  const headingId = useId()
  return <section aria-labelledby={headingId} className={'panel ' + className}><div className="panel-heading"><h2 id={headingId}>{title}</h2>{aside}</div>{children}</section>
}

export function Empty({ title, children, action, titleLevel = 2 }: { title: string; children: ReactNode; action?: ReactNode; titleLevel?: 1 | 2 }) {
  const Heading = titleLevel === 1 ? 'h1' : 'h2'
  return <div className="empty"><span className="tile-icon" aria-hidden="true"><Files size={22} /></span><Heading tabIndex={titleLevel === 1 ? -1 : undefined}>{title}</Heading><p>{children}</p>{action}</div>
}

export function Loading({ label = 'Loading data', layout = 'rows' }: { label?: string; layout?: 'rows' | 'metrics' }) {
  return <div className={'loading-state loading-' + layout} role="status">
    <span>{label}…</span>
    <div className="skeleton-grid" aria-hidden="true"><div /><div /><div /></div>
  </div>
}

export function ErrorNotice({ error, retry, missing }: { error: Error; retry?: () => void; missing?: ReactNode }) {
  const detail = error instanceof ApiError ? error : null
  return <div className="notice error"><AlertCircle size={19} aria-hidden="true" /><div><div role="alert"><strong>{error.message}</strong>
    {!!detail?.problems.length && <ul>{detail.problems.map((item, index) => <li key={index}>{item}</li>)}</ul>}
    </div>{detail?.status === 404 ? missing : retry && <Button type="button" onClick={retry}>Try again</Button>}</div></div>
}

export function Status({ decided }: { decided: boolean }) {
  return <span className={'badge ' + (decided ? 'success' : 'warning')}><i />{decided ? 'Decided' : 'Awaiting decision'}</span>
}

export function Progress({ decided, findings }: Pick<Schema['Run'], 'decided' | 'findings'>) {
  const value = percent(decided, findings)
  return <div className="progress"><div className="progress-label"><span>{findings ? count(decided) + ' of ' + count(findings) + ' decided' : 'No findings'}</span>{findings > 0 && <strong>{value}%</strong>}</div>
    {findings > 0 && <progress aria-label="Findings with a decision" value={decided} max={findings} />}</div>
}

export function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link className="text-link" to={to}>{children}<ArrowUpRight size={15} aria-hidden="true" /></Link>
}
