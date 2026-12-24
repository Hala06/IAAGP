import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowRight, CheckCircle2, FileSpreadsheet, Layers3, UploadCloud, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { api, ApiError, type Schema } from '../../api/client'
import { count, ErrorNotice, findingsLink, Loading, PageTitle, Panel } from '../../components/shared'
import { Button } from '../../components/ui/button'

function FileField({ label, file, onChange, disabled }: {
  label: string; file: File | null; onChange: (file: File | null) => void; disabled: boolean
}) {
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  return <div className="upload-field">
    <strong>{label}</strong>
    <div className={'dropzone ' + (dragging ? 'dragging' : '')} onDragOver={event => { event.preventDefault(); if (!disabled) setDragging(true) }}
      onDragLeave={() => setDragging(false)} onDrop={event => {
        event.preventDefault()
        setDragging(false)
        if (!disabled && event.dataTransfer.files[0]) onChange(event.dataTransfer.files[0])
      }}>
      <FileSpreadsheet size={21} />
      <div className="file-info">{file ? <><span className="mono">{file.name}</span><small>{count(file.size)} bytes</small></> : <span>Drag a CSV here</span>}</div>
      <input ref={input} type="file" accept=".csv,text/csv,text/plain" className="sr-only" tabIndex={-1} aria-label={label} disabled={disabled}
        onChange={event => { if (event.target.files?.[0]) onChange(event.target.files[0]); event.target.value = '' }} />
      <Button type="button" disabled={disabled} onClick={() => input.current?.click()} aria-label={(file ? 'Replace ' : 'Choose ') + label}>{file ? 'Replace' : 'Browse'}</Button>
      {file && <Button type="button" disabled={disabled} className="icon-button" variant="ghost" aria-label={'Remove ' + label} onClick={() => onChange(null)}><X size={17} /></Button>}
    </div>
  </div>
}

export function Imports() {
  const datasets = useQuery({ queryKey: ['datasets'], queryFn: api.datasets })
  const cache = useQueryClient()
  const [method, setMethod] = useState<'dataset' | 'upload'>('dataset')
  const [name, setName] = useState('')
  const [asOf, setAsOf] = useState('')
  const [staff, setStaff] = useState<File | null>(null)
  const [grants, setGrants] = useState<File | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [uncertain, setUncertain] = useState(false)
  const [result, setResult] = useState<Schema['ImportResult'] | null>(null)
  const lock = useRef(false)
  const resultHeading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { if (result) resultHeading.current?.focus() }, [result])
  const chosen = name || datasets.data?.[0]?.name || ''

  async function submit() {
    if (lock.current || uncertain || (method === 'dataset' ? !chosen : !staff || !grants)) return
    lock.current = true
    setPending(true)
    setError(null)
    setResult(null)
    try {
      if (method === 'upload' && staff && grants) {
        const problems: string[] = []
        for (const file of [staff, grants]) {
          if (file.size > 1_000_000) problems.push(file.name + ' exceeds 1,000,000 bytes.')
          else {
            const bytes = await file.arrayBuffer()
            try { new TextDecoder('utf-8', { fatal: true }).decode(bytes) }
            catch { problems.push(file.name + ' could not be decoded as UTF-8.') }
          }
        }
        if (problems.length) {
          setError(new ApiError('Selected files did not pass the local file checks.', 422, problems))
          return
        }
      }
      const saved = method === 'dataset' ? await api.importDataset(chosen, asOf) : await api.upload(staff!, grants!, asOf)
      setResult(saved)
      await Promise.all(['summary', 'runs', 'findings', 'health'].map(key => cache.invalidateQueries({ queryKey: [key] })))
    } catch (failure) {
      setError(failure instanceof Error ? failure : new Error('The import failed.'))
      if (failure instanceof ApiError && (failure.status === 0 || failure.status >= 500)) setUncertain(true)
    } finally {
      lock.current = false
      setPending(false)
    }
  }

  return <>
    <PageTitle title="Import Centre" description="Use the built-in fictional records or upload your own synthetic staff and grant CSVs." />
    <div className="import-grid">
      <div className="stack">
        <section className="panel method-picker" aria-label="Import method">
          <Button aria-pressed={method === 'dataset'} onClick={() => { setMethod('dataset'); setError(null) }} disabled={pending}><Layers3 size={17} /> Built-in datasets</Button>
          <Button aria-pressed={method === 'upload'} onClick={() => { setMethod('upload'); setError(null) }} disabled={pending}><UploadCloud size={17} /> Upload CSV files</Button>
        </section>
        <form className="panel import-form" onSubmit={event => { event.preventDefault(); void submit() }}>
          {method === 'dataset' ? <>
            <h2>Choose a synthetic dataset</h2>
            <p className="panel-copy">Use Sample for a first review, Messy to inspect original formatting, or Invalid to demonstrate validation.</p>
            {datasets.isPending && <Loading label="Loading synthetic datasets" />}
            {datasets.isError && <ErrorNotice error={datasets.error} retry={() => void datasets.refetch()} />}
            <fieldset className="dataset-list" disabled={pending}><legend className="sr-only">Synthetic datasets</legend>
              {datasets.data?.map(dataset => <label key={dataset.name} className="dataset-option">
                <input type="radio" name="dataset" checked={chosen === dataset.name} onChange={() => setName(dataset.name)} />
                <span className="tile-icon">{dataset.name === 'invalid' ? <AlertTriangle size={19} /> : <Layers3 size={19} />}</span>
                <span><strong>{dataset.name === 'sample' ? 'Sample' : dataset.name === 'messy' ? 'Messy' : dataset.name === 'invalid' ? 'Invalid' : dataset.name}</strong><small>{dataset.description}</small></span>
              </label>)}
            </fieldset>
          </> : <>
            <h2>Select source files</h2>
            <FileField label="Staff CSV" file={staff} onChange={setStaff} disabled={pending} />
            <FileField label="Grants CSV" file={grants} onChange={setGrants} disabled={pending} />
          </>}
          <label className="date-field">Review date <span className="muted">(optional)</span><input type="date" value={asOf} onChange={event => setAsOf(event.target.value)} disabled={pending} /><small>Leave blank to use the server’s local date.</small></label>
          {error && <ErrorNotice error={error} />}
          {uncertain && <div className="notice warning" role="status"><div><strong>Import outcome unconfirmed</strong><p>Check Access Reviews for a new run before trying again.</p><Button asChild><Link to="/reviews">Check review runs</Link></Button></div></div>}
          <Button type="submit" variant="primary" disabled={pending || uncertain || (method === 'dataset' ? !chosen : !staff || !grants)}><UploadCloud size={17} />{pending ? 'Importing…' : method === 'dataset' ? 'Import dataset' : 'Import CSV files'}</Button>
        </form>
        {result && <section className="panel import-success" role="status"><CheckCircle2 size={23} /><div>
          <h2 ref={resultHeading} tabIndex={-1}>Review RUN-{result.run.id} created</h2><p>{result.message}</p>
          <div className="actions"><Button asChild><Link to={'/reviews/' + result.run.id}>Open review <ArrowRight size={16} /></Link></Button><Button asChild><Link to={findingsLink({ run_id: result.run.id })}>View findings <ArrowRight size={16} /></Link></Button></div>
        </div></section>}
      </div>
      <div className="stack"><Panel title="File requirements" aside={<FileSpreadsheet size={19} />}>
        <dl className="facts"><div><dt>Staff headers</dt><dd className="mono">id,status,role</dd></div><div><dt>Grant headers</dt><dd className="mono">id,access,expires</dd></div><div><dt>Encoding</dt><dd>UTF-8, optional BOM</dd></div><div><dt>Maximum file size</dt><dd>1,000,000 bytes per file</dd></div></dl>
        <p className="panel-copy">Use YYYY-MM-DD for expiry dates. Keep the trailing comma when a grant has no expiry.</p>
      </Panel><Panel title="What an import saves"><p className="panel-copy">Each successful import creates a new review run. Findings retain the original flagged grant and matching owner evidence.</p><p className="panel-copy">Validation errors are shown together so you can correct the source CSVs before trying again.</p></Panel></div>
    </div>
  </>
}
