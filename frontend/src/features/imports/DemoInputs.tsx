import { Link } from 'react-router'
import { sample } from '../../api/sample'
import { PageTitle, Panel } from '../../components/shared'
import { Button } from '../../components/ui/button'

export function DemoInputs() {
  return <>
    <PageTitle title="Synthetic inputs" description="The bundled sample was reviewed by the local FastAPI service as of 2026-12-10. CSV uploads are available in the local version."
      actions={<Button asChild variant="primary"><Link to="/findings">View findings</Link></Button>} />
    <div className="split">
      <Panel title="Staff CSV"><pre className="demo-csv">{sample.staff}</pre></Panel>
      <Panel title="Grants CSV"><pre className="demo-csv">{sample.grants}</pre></Panel>
    </div>
    <Panel title="Review rules">
      <p>IAAGP flags unknown owners, owners without active status, admin grants outside IT, and grants past their expiry date.</p>
      <p className="panel-copy">The active IT administrator E001 passes the checks. The other four grants each trigger one finding.</p>
    </Panel>
  </>
}
