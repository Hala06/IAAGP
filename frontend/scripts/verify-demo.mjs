import { chromium } from 'playwright'
import assert from 'node:assert/strict'

const base = new URL(process.argv[2])
const browser = await chromium.launch({ channel: 'chrome' })
try {
  for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport, isMobile: viewport.width < 600, hasTouch: viewport.width < 600 })
    const violations = []
    page.on('pageerror', error => violations.push(error.message))
    page.on('request', request => {
      const url = new URL(request.url())
      if (url.origin !== base.origin || url.pathname.startsWith('/api/') || request.method() !== 'GET') {
        violations.push(request.method() + ' ' + url.origin + url.pathname)
      }
    })
    page.setDefaultTimeout(30000)
    const button = name => page.getByRole('button', { name, exact: true })
    const link = name => page.getByRole('link', { name, exact: true })
    const checkWidth = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await page.goto(base.href, { waitUntil: 'domcontentloaded' })
    await page.getByText('Synthetic demo', { exact: true }).waitFor()
    await page.getByText('0 decisions recorded').waitFor()
    await checkWidth()
    await page.getByRole('main').getByRole('link', { name: 'Synthetic inputs' }).click()
    await page.getByText('E002,active,Marketing', { exact: false }).waitFor()
    await page.getByText('E002,admin,', { exact: false }).waitFor()
    await link('View findings').click()
    await link('F-1').waitFor()
    assert.equal(await page.locator('tbody tr').count(), 4)
    await checkWidth()
    await link('F-1').click()
    await page.getByText('IAAGP records your recommendation', { exact: false }).waitFor()
    assert.match(await page.locator('.evidence-grid').innerText(), /Marketing/)
    await page.getByLabel('Recommendation', { exact: true }).selectOption('Escalate')
    await page.getByLabel('Reviewer name').fill('Synthetic reviewer')
    const rationale = 'Confirm admin access with the fictional owner.'
    await page.getByLabel('Rationale').fill(rationale)
    await button('Review decision').click()
    await button('Record decision').click()
    await page.getByText('Saved in this browser tab.', { exact: false }).waitFor()
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.getByText(rationale, { exact: true }).waitFor()
    await checkWidth()
    await link('Full history').click()
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.getByText(rationale, { exact: true }).waitFor()
    assert.match(await page.locator('.timeline').innerText(), /Escalate/)
    await page.goto(base.href, { waitUntil: 'domcontentloaded' })
    await page.getByText('1 decision recorded').waitFor()
    page.once('dialog', dialog => dialog.accept())
    await button('Reset demo').click()
    await page.getByText('0 decisions recorded').waitFor()
    await page.goto(new URL('/findings/1', base).href, { waitUntil: 'domcontentloaded' })
    await page.getByText('No decisions recorded yet.', { exact: false }).waitFor()
    assert.deepEqual(violations, [])
    console.log('Verified', base.origin, viewport.width, 'px, sample, finding, persistence, history, reset and network isolation')
    await page.close()
  }
} finally {
  await browser.close()
}
