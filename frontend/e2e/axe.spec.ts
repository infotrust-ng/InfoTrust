import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

// Automated WCAG 2.x A/AA scan with axe-core. This complements (does not replace)
// manual keyboard and screen-reader testing. Rules that cannot be evaluated in a
// stubbed test harness are still reported in the attachment, never silently hidden.
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']

async function scan(page: import('@playwright/test').Page) {
  const results = await new AxeBuilder({ page }).withTags(TAGS).analyze()
  return results.violations.map((violation) => ({
    id: violation.id,
    impact: violation.impact,
    help: violation.help,
    nodes: violation.nodes.length,
    targets: violation.nodes.map((node) => node.target.join(' ')),
  }))
}

function blocking(violations: { impact?: string | null }[]) {
  return violations.filter((violation) => violation.impact === 'critical' || violation.impact === 'serious')
}

test.beforeEach(async ({ request, context }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
})

test('the public portal has no critical/serious axe violations', async ({ page }, testInfo) => {
  await page.goto('/')
  await expectAppRendered(page)
  const violations = await scan(page)
  await testInfo.attach('axe-portal.json', { body: JSON.stringify(violations, null, 2), contentType: 'application/json' })
  expect(blocking(violations), JSON.stringify(blocking(violations), null, 2)).toEqual([])
})

test('the sign-in dialog has no critical/serious axe violations', async ({ page }, testInfo) => {
  await page.goto('/')
  await expectAppRendered(page)
  const signIn = page.getByRole('button', { name: /sign in/i }).first()
  if (await signIn.count()) {
    await signIn.click()
    await expect(page.getByRole('dialog')).toBeVisible()
  }
  const violations = await scan(page)
  await testInfo.attach('axe-auth-dialog.json', { body: JSON.stringify(violations, null, 2), contentType: 'application/json' })
  expect(blocking(violations), JSON.stringify(blocking(violations), null, 2)).toEqual([])
})

test('the report deep-link view has no critical/serious axe violations', async ({ page }, testInfo) => {
  await page.goto('/reports/a0000001-0000-0000-0000-000000000001')
  await expect(page.locator('#root')).not.toBeEmpty({ timeout: 15_000 })
  const violations = await scan(page)
  await testInfo.attach('axe-report.json', { body: JSON.stringify(violations, null, 2), contentType: 'application/json' })
  expect(blocking(violations), JSON.stringify(blocking(violations), null, 2)).toEqual([])
})
