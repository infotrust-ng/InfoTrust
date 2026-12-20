import { expect, test } from '@playwright/test'

// Claim submission has no queue or workers behind it yet, so nothing may offer it.
test('no page offers a way to send a claim while submission is closed', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('form[role="search"] button[type="submit"]')).toBeVisible()
  const menu = page.getByRole('button', { name: /menu/i }).first()
  if (await menu.isVisible()) await menu.click()
  await expect(page.getByRole('button', { name: /submit claim|submit for verification|send it to be checked|upload any media/i })).toHaveCount(0)
})
