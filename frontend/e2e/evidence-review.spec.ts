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
    suggested_scope: id[0] === '2'
      ? { jurisdiction: 'nigeria', election_type: 'governorship', reason: 'The title is about the governorship election only.', version: 'review-scope-v1' }
      : null,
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
      return reply({ rejected: true, already_rejected: false, rejected_at: '2026-12-23T10:13:00+00:00' })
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
  // No time to type: the server stamps approvals and rejections itself.
  await expect(page.getByLabel('Election type')).toBeVisible()
  await expect(page.getByLabel(/effective from/i)).toHaveCount(0)
  await page.getByRole('button', { name: 'Reject this document' }).click()
  const confirm = page.getByRole('button', { name: 'Confirm rejection' })
  await expect(confirm).toBeDisabled()
  await page.getByLabel('Why are you rejecting this document?').fill('Only download links')
  await confirm.click()

  await expect(page.getByRole('status').filter({ hasText: /Document rejected on .*2026/ })).toBeInViewport()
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

test('pending pages are ranked by score, with the reasons shown before approving', async ({ page, context, request }) => {
  await setHost(request, { build: 'A', rewrite: 'fixed', navigationStatus: 200 })
  await stubApi(context, 'healthy')
  const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' }
  const ranking = {
    version: 'review-rank-v1', questions_total: 23,
    items: [
      {
        document_id: ids[1], rank: 1, score: 65, coverage_points: 35, quality_points: 30,
        covers: [{ question: 'What is an election?', new: true }, { question: 'Who can vote?', new: false }],
        checks: [{ label: 'Official publisher', points: 20, max: 20 }],
        flags: ['Only mentions past years (newest 2023). Check that old dates are not given as current.'],
      },
      {
        document_id: ids[0], rank: 2, score: 30, coverage_points: 0, quality_points: 30,
        covers: [], checks: [{ label: 'Official publisher', points: 20, max: 20 }],
        flags: ['Answers none of the common voter questions.'],
      },
    ],
  }
  await context.route(/\/api\/v1\/(auth\/me|review\/)/, async route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    const reply = (data: unknown) => route.fulfill({ json: { data, request_id: 'r' }, headers: cors })
    if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors })
    if (path.endsWith('/auth/me')) return reply(reviewer)
    if (path.endsWith('/review/evidence')) return reply({ pending_documents: ids, pending_corrections: [], conflicts: [] })
    if (path.endsWith('/review/evidence/ranking')) return reply(ranking)
    if (path.endsWith('/review/approved-documents')) return reply({ items: [] })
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
  await page.getByRole('button', { name: 'Evidence documents (2)' }).click()

  // The newer page ranks first and opens first, though the queue sends it second.
  const items = page.getByRole('list').filter({ has: page.getByText('Notice 1') }).getByRole('button')
  await expect(items.first()).toContainText('Notice 2')
  await expect(items.first()).toContainText('#1')
  await expect(items.first()).toContainText('65/100')
  await expect(items.first()).toContainText('1 warning')
  const breakdown = page.getByRole('region', { name: 'Ranking' })
  await expect(breakdown).toContainText('Rank 1 of 2')
  await expect(breakdown.getByRole('meter', { name: 'Answers voter questions' })).toHaveAttribute('aria-valuenow', '35')
  await expect(breakdown).toContainText('Only mentions past years (newest 2023)')
  await breakdown.getByText('Answers 2 common questions, 1 not answered by any page in use').click()
  await expect(breakdown.getByText('What is an election?')).toBeVisible()
  // The scope is filled in for the reviewer, who can still change it.
  await expect(page.getByLabel('Jurisdiction')).toHaveValue('nigeria')
  await expect(page.getByLabel('Election type')).toHaveValue('governorship')
  const why = page.getByText('Filled in from the page. The title is about the governorship election only.')
  await expect(why).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('evidence-ranking.png'), fullPage: true })
  await page.getByLabel('Election type').selectOption('general')
  await expect(why).toHaveCount(0)


  // The reviewer can go back to the queue's own order.
  await page.getByRole('button', { name: 'Oldest first' }).click()
  await expect(page.getByRole('button', { name: 'Oldest first' })).toHaveAttribute('aria-pressed', 'true')
  await expect(items.first()).toContainText('Notice 1')
  await expect(items.first()).toContainText('#2')
})
