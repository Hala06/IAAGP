import { expect, test } from '@playwright/test'
import { resolve } from 'node:path'

test('CSV evidence, rejected writes and persistent recommendation', async ({ page, request }) => {
  const before = await (await request.get('/api/runs')).json()
  await page.goto('/imports')
  await page.getByRole('button', { name: 'Upload CSV files' }).click()
  await page.getByLabel('Review date').fill('2026-12-10')
  const upload = async (folder: string, prefix: string) => {
    for (const file of ['staff', 'grants']) {
      await page.getByLabel(file === 'staff' ? 'Staff CSV' : 'Grants CSV', { exact: true })
        .setInputFiles(resolve('../data', folder, prefix + file + '.csv'))
    }
    await page.getByRole('button', { name: 'Import CSV files' }).click()
  }
  await upload('examples', 'bad_')
  await expect(page.getByRole('alert')).toContainText('duplicate staff ID')
  expect(await (await request.get('/api/runs')).json()).toEqual(before)
  await upload('', '')
  await expect(page.locator('.import-success')).toContainText('5 grants reviewed, 4 findings')
  await page.getByRole('link', { name: 'View findings' }).click()
  const rows = page.locator('tbody tr')
  await expect(rows).toHaveCount(4)
  for (const [index, [account, reason]] of [
    ['E002', 'Admin outside approved IT role'], ['E003', 'Owner not confirmed active'],
    ['E004', 'Expired grant'], ['E999', 'Unknown owner'],
  ].entries()) {
    await expect(rows.nth(index)).toContainText(account)
    await expect(rows.nth(index)).toContainText(reason)
  }
  await rows.first().getByRole('link').first().click()
  await expect(page.locator('.evidence-grid')).toContainText('Marketing')
  await page.getByLabel('Recommendation', { exact: true }).selectOption('Escalate')
  await page.getByLabel('Reviewer name').fill('Synthetic reviewer')
  const rationale = 'Confirm Marketing admin access with the fictional owner.'
  await page.getByLabel('Rationale').fill(rationale)
  const confirm = async (account: string) => {
    await page.getByLabel('Account confirmation').fill(account)
    await page.getByRole('button', { name: 'Review decision' }).click()
    await page.getByRole('button', { name: 'Record decision', exact: true }).click()
  }
  await confirm('E003')
  await expect(page.getByRole('alert')).toContainText('Account mismatch')
  const history = '/api' + new URL(page.url()).pathname + '/decisions'
  expect((await (await request.get(history)).json()).decisions).toEqual([])
  await confirm('E002')
  await expect(page.getByText('Recorded only.', { exact: false })).toBeVisible()
  await page.reload()
  await expect(page.locator('.timeline li')).toHaveCount(1)
  await expect(page.locator('.timeline')).toContainText('Escalate')
  await expect(page.locator('.timeline')).toContainText(rationale)
})
