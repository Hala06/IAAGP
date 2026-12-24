import { expect, test, type Page } from '@playwright/test'
import { resolve } from 'node:path'

const date = '2026-12-10'
const account = 'DEMO-' + 'ABCDEFGHIJKLMN'.repeat(8)

async function importDataset(page: Page, title: string) {
  await page.goto('/imports')
  await page.getByRole('radio', { name: new RegExp(title) }).check()
  await page.getByLabel('Review date').fill(date)
  await page.getByRole('button', { name: 'Import dataset' }).click()
}

async function submitDecision(page: Page, decision: string, rationale: string) {
  await page.getByLabel('Recommendation', { exact: true }).selectOption(decision)
  await page.getByLabel('Reviewer name').fill('Demo reviewer')
  await page.getByLabel('Rationale').fill(rationale)
  await page.getByRole('button', { name: 'Review decision' }).click()
  await expect(page.getByRole('dialog', { name: 'Confirm decision' })).toContainText(decision)
  await expect(page.getByRole('button', { name: 'Cancel', exact: true })).toBeFocused()
  await page.getByRole('button', { name: 'Record decision', exact: true }).click()
}

test('local synthetic review workflow and responsive views', async ({ page, request }, info) => {
  const capture = async (name: string, fullPage = false) => {
    await page.evaluate(() => document.fonts.ready.then(() => undefined))
    await page.screenshot({ path: info.outputPath(name + '.png'), fullPage, animations: 'disabled' })
  }

  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Start your first access review' })).toBeVisible()
  await page.route('**/api/summary', route => route.abort(), { times: 1 })
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('local API')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('heading', { name: 'Start your first access review' })).toBeVisible()

  await importDataset(page, 'Sample')
  await expect(page.getByRole('status').filter({ hasText: 'Review RUN-1 created' })).toContainText('5 grants reviewed, 4 findings')
  await importDataset(page, 'Messy')
  await expect(page.getByRole('status').filter({ hasText: 'Review RUN-2 created' })).toContainText('3 grants reviewed, 2 findings')
  await importDataset(page, 'Invalid')
  await expect(page.getByRole('alert')).toContainText('duplicate staff ID')
  expect(await (await request.get('/api/runs')).json()).toHaveLength(2)
  await capture('import-centre', true)

  await page.goto('/findings?run_id=2&reason=admin_outside_it')
  await expect(page.getByRole('row')).toHaveCount(2)
  await page.getByRole('link', { name: 'F-5', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Finding F-5' })).toBeFocused()
  await page.getByText('View raw JSON').click()
  await expect(page.locator('pre')).toContainText('"status": "  ACTIVE "')
  await expect(page.locator('pre')).toContainText('"expires": " 2026-12-10"')
  await page.getByText('View raw JSON').click()
  await page.getByLabel('Account confirmation').fill('wrong-account')
  await submitDecision(page, 'Escalate', 'Synthetic account mismatch check.')
  await expect(page.getByRole('alert')).toContainText('Account mismatch')
  await page.getByLabel('Account confirmation').fill('E002')

  await page.route('**/api/findings/5/decisions', async route => {
    expect(route.request().method()).toBe('POST')
    await route.fetch()
    await route.abort()
  }, { times: 1 })
  await submitDecision(page, 'Escalate', 'Validate the admin grant with the fictional owner.')
  await expect(page.getByRole('button', { name: 'Check stored history' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Review decision' })).toBeDisabled()
  await page.reload()
  await page.getByRole('button', { name: 'Check stored history' }).click()
  await expect(page.getByText('The decision is present in the stored history.', { exact: false })).toBeVisible()

  await submitDecision(page, 'Accept exception', 'Documented temporary exception for the synthetic review.')
  await expect(page.getByText('Recorded only.', { exact: false })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Decision history (2)' })).toBeVisible()
  await capture('finding-investigation', true)
  await page.getByRole('link', { name: 'Full history' }).click()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Decision History', exact: true })).toBeVisible()
  await expect(page.locator('.timeline > li')).toHaveCount(2)
  await expect(page.locator('.timeline > li').first()).toContainText('Escalate')
  await expect(page.locator('.timeline > li').last()).toContainText('Accept exception')
  await capture('decision-history')

  const summary = await (await request.get('/api/summary')).json()
  expect(summary).toMatchObject({ runs: 2, decided: 1, decisions_recorded: 2, findings_by_latest_decision: { 'Accept exception': 1, Escalate: 0 } })
  await page.goto('/')
  await expect(page.getByText('2 decisions recorded')).toBeVisible()
  await capture('dashboard-dark', true)
  await page.getByRole('button', { name: 'Switch to light theme' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await expect(page.getByText('2 decisions recorded')).toBeVisible()
  await capture('dashboard-light', true)
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()

  await page.goto('/findings')
  await expect(page.getByRole('row')).toHaveCount(7)
  await capture('findings', true)
  await page.getByLabel('Review status').selectOption('decided')
  await expect(page).toHaveURL(/status=decided/)
  await expect(page.getByRole('row')).toHaveCount(2)
  await page.getByLabel('Current outcome').selectOption('Escalate')
  await expect(page.getByRole('heading', { name: 'No matching findings' })).toBeVisible()
  await page.getByRole('button', { name: 'Reset filters' }).click()

  await page.goto('/imports')
  await page.getByRole('button', { name: 'Upload CSV files' }).click()
  await page.getByLabel('Staff CSV', { exact: true }).setInputFiles({ name: 'staff.csv', mimeType: 'text/csv', buffer: Buffer.from('id,status,role\nCLEAN,active,IT\n') })
  await page.getByLabel('Grants CSV', { exact: true }).setInputFiles({ name: 'grants.csv', mimeType: 'text/csv', buffer: Buffer.from('id,access,expires\n' + account + ',read,\n' + Array.from({length: 11}, (_, i) => 'X' + i + ',read,\n').join('')) })
  await page.getByLabel('Review date').fill(date)
  await page.getByRole('button', { name: 'Import CSV files', exact: true }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Review RUN-3 created' })).toContainText('12 grants reviewed, 12 findings')
  await page.getByRole('link', { name: 'View findings' }).click()
  await expect(page.getByText(account, { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(page).toHaveURL(/offset=10/)
  await expect(page.getByRole('row')).toHaveCount(3)
  await page.getByLabel('Review status').selectOption('undecided')
  await expect(page).not.toHaveURL(/offset=/)
  await page.getByRole('link', { name: 'F-7', exact: true }).click()
  await expect(page.getByRole('heading', { name: account })).toBeVisible()
  await submitDecision(page, 'Escalate', 'Confirm that a long synthetic account is usable.')
  await expect(page.getByText('Recorded only.', { exact: false })).toBeVisible()

  for (const [path, message] of [['/findings/999', 'No finding with ID'], ['/reviews/999', 'No review run with ID']]) {
    await page.goto(path)
    await expect(page.getByRole('alert')).toContainText(message)
  }
  for (const [width, height] of [[1920,1080],[1440,900],[1280,720],[768,1024],[390,844],[360,800],[720,450]]) {
    await page.setViewportSize({width,height})
    for (const [path, title] of [['/', 'Overview'], ['/findings', 'Findings'], ['/findings/7', 'Finding F-7'], ['/imports', 'Import Centre']]) {
      await page.goto(path)
      await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
      const ready = path === '/' ? page.getByText('3 decisions recorded') :
          path === '/findings' ? page.getByRole('table') :
          path === '/findings/7' ? page.getByRole('heading', { name: account }) :
          page.getByRole('radio', { name: /Sample/ })
      await expect(ready).toBeVisible()
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth), { message: path + ' at ' + width + 'px' }).toBeLessThanOrEqual(width)
      if (width === 390) {
        await expect(page.getByRole('button', { name: 'Open navigation' })).toBeVisible()
        await capture('mobile-' + (path === '/' ? 'dashboard' : path.replaceAll('/', '-').slice(1)), true)
      }
    }
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Access Reviews' }).click()
  await expect(page.getByRole('heading', { name: 'Access Reviews' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.locator(':focus-visible')).toHaveCount(1)

  const clean = await request.post('/api/runs', { multipart: {
    as_of: date,
    staff_file: { name: 'staff.csv', mimeType: 'text/csv', buffer: Buffer.from('id,status,role\nCLEAN,active,IT\n') },
    grants_file: { name: 'grants.csv', mimeType: 'text/csv', buffer: Buffer.from('id,access,expires\nCLEAN,admin,\n') },
  } })
  expect(clean.status()).toBe(201)
  const { run } = await clean.json()
  expect(run.findings).toBe(0)
  await page.goto('/reviews/' + run.id)
  await expect(page.getByText('No grants triggered a finding in this review.')).toBeVisible()
})

test('record a short portfolio walkthrough', async ({ browser }, info) => {
  test.skip(process.env.IAAGP_RECORD !== '1', 'Opt in to the walkthrough video.')
  const context = await browser.newContext({
    baseURL: 'http://127.0.0.1:18519',
    viewport: { width: 1440, height: 900 },
    recordVideo: { dir: info.outputPath('recording'), size: { width: 1440, height: 900 } },
  })
  const page = await context.newPage()
  try {
    await importDataset(page, 'Sample')
    const imported = page.getByRole('status').filter({ hasText: /Review RUN-\d+ created/ })
    await expect(imported).toBeVisible()
    await page.waitForTimeout(1200)
    await page.getByRole('link', { name: 'Open review' }).click()
    await expect(page.getByRole('heading', { name: 'Review summary' })).toBeVisible()
    await page.waitForTimeout(1500)
    await page.getByRole('link', { name: 'View run findings' }).click()
    await expect(page.getByRole('table')).toBeVisible()
    await page.waitForTimeout(1500)
    await page.getByRole('link', { name: /Open finding/ }).first().click()
    await expect(page.getByRole('heading', { name: 'Original evidence' })).toBeVisible()
    await page.waitForTimeout(1700)
    await submitDecision(page, 'Escalate', 'Review the fictional admin grant with the access owner.')
    await expect(page.getByText('Recorded only.', { exact: false })).toBeVisible()
    await page.waitForTimeout(1600)
    await page.getByRole('link', { name: 'Full history' }).click()
    await expect(page.locator('.timeline > li')).toHaveCount(1)
    await page.waitForTimeout(1500)
    await page.getByRole('link', { name: 'Overview' }).click()
    await expect(page.getByRole('heading', { name: 'Findings with a decision' })).toBeVisible()
    await page.waitForTimeout(2000)
  } finally {
    await context.close()
  }
  await page.video()?.saveAs(resolve(info.outputDir, 'iaagp-walkthrough.webm'))
})
