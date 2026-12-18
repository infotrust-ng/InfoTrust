import { test, expect } from '@playwright/test'
import { expectAppRendered, setHost, stubApi } from './support/helpers'

const ids = ['11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222']
const reviewer = { subject: 'reviewer-fixture', role: 'reviewer' }

function detail(id: string) {
  return {
    representation: {
      document_id: id, title: `Notice ${id[0]}`, publisher: 'Fixture commission',
      canonical_url: 'https://commission.example/notice', series_key: 's', version_number: 1,
      content_hash: 'a'.repeat(64), retrieved_at: '2026-12-18T11:00:00Z',
    },
    review_digest: id[0].repeat(64), text_content: 'Download', reviewed: false, series_versions: [], acquisition: null,
  }
}

test('a reviewer sees the pending count at once and can reject a document', async ({ page, context, request }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
  let pending = [...ids]
  const rejections: unknown[] = []
  const withdrawals: unknown[] = []
  const approved = [{
    id: ids[0], title: 'Election home page', url: 'https://commission.example/', version_number: 1,
    approved_at: '2026-12-18T11:00:00Z', in_use: true, review_digest: '9'.repeat(64),
  }]
  const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' }
  await context.route(/\/api\/v1\/(auth\/me|review\/)/, async route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    const reply = (data: unknown) => route.fulfill({ json: { data, request_id: 'r' }, headers: cors })
    if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors })
    if (path.endsWith('/auth/me')) return reply(reviewer)
    if (path.endsWith('/review/evidence')) return reply({ pending_documents: pending, pending_corrections: [], conflicts: [] })
    if (path.endsWith('/reject')) {
      rejections.push({ path, body: req.postDataJSON() })
      pending = pending.slice(1)
      return reply({ rejected: true, already_rejected: false })
    }
    if (path.endsWith('/review/approved-documents')) return reply({ items: approved })
    if (path.endsWith('/withdraw')) {
      withdrawals.push({ path, body: req.postDataJSON() })
      approved[0].in_use = false
      return reply({ in_use: false, changed: true })
    }
    if (path.includes('/review/documents/')) return reply(detail(path.split('/').pop()!))
    return reply([])
  })
  await page.addInitScript(user => {
    localStorage.setItem('election_auth_token', 'fixture-token')
    localStorage.setItem('election_current_user', JSON.stringify(user))
  }, reviewer)

  await page.goto('/')
  await expectAppRendered(page)
  const menu = page.getByRole('button', { name: 'Toggle mobile menu' })
  if (await menu.isVisible()) await menu.click()
  else await page.getByRole('button', { name: /^User menu for/ }).click()
  await page.getByRole('button', { name: /^(Workspace Desk|Open Workspace)$/ }).click()
  await page.getByRole('button', { name: /review queue/i }).filter({ visible: true }).first().click()

  // The count is right before the tab has ever been opened.
  const tab = page.getByRole('button', { name: 'Evidence documents (2)' })
  await expect(tab).toBeVisible()
  await tab.click()
  await page.getByRole('button', { name: 'Reject this document' }).click()
  const confirm = page.getByRole('button', { name: 'Confirm rejection' })
  await expect(confirm).toBeDisabled()
  await page.getByLabel('Why are you rejecting this document?').fill('Only download links')
  await confirm.click()

  await expect(page.getByRole('status').filter({ hasText: 'Document rejected' })).toBeInViewport()
  await expect(page.getByRole('button', { name: 'Evidence documents (1)' })).toBeVisible()
  expect(rejections).toEqual([{
    path: `/api/v1/review/documents/${ids[0]}/reject`,
    body: { expected_review_digest: '1'.repeat(64), reason: 'Only download links' },
  }])

  // An approved page can be taken out of use, with a reason.
  await page.getByRole('button', { name: 'Withdraw Election home page' }).click()
  const withdraw = page.getByRole('button', { name: 'Confirm withdrawal' })
  await expect(withdraw).toBeDisabled()
  await page.getByLabel('Why are you withdrawing this page?').fill('Shows a wrong countdown')
  await withdraw.click()
  await expect(page.getByRole('status').filter({ hasText: 'Page withdrawn' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Restore Election home page' })).toBeVisible()
  expect(withdrawals).toEqual([{
    path: `/api/v1/review/documents/${ids[0]}/withdraw`,
    body: { expected_review_digest: '9'.repeat(64), reason: 'Shows a wrong countdown' },
  }])
  await page.screenshot({ path: test.info().outputPath('evidence-review.png') })
})
