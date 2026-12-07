import { expect, test } from '@playwright/test';

test('uploads, searches, and corrects a real invoice through the dashboard', async ({ page }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const unique = Date.now();
  const filename = `Invoice-${unique}.csv`;
  const csv = [
    'Invoice number,Invoice date,Supplier,Customer,Subtotal,Tax,Total,Currency,Description,Quantity,Unit price,Amount',
    `UX-${unique},2026-03-22,Northern Mill,North Branch,120,20,145,USD,Shipping crate,2,60,120`,
  ].join('\n');
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Document workspace' })).toBeVisible();
  await page.locator('input[type=file]').setInputFiles({ name: filename, mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await expect(page.getByText('1 file added to the processing queue.')).toBeVisible();
  const search = page.getByRole('searchbox');
  await search.fill(`UX-${unique}`);
  await search.press('Enter');
  const file = page.getByRole('button', { name: new RegExp(filename) }).first();
  await expect(file).toBeVisible({ timeout: 13_000 });
  await expect(page.getByRole('row', { name: new RegExp(filename) }).getByText(`UX-${unique}`)).toBeVisible({ timeout: 13_000 });
  await file.click();
  const dialog = page.getByRole('dialog');
  await expect(page.getByText('Subtotal plus tax does not match the total.')).toBeVisible();
  await expect(dialog.getByText('Total (flagged)')).toBeAttached();
  await expect(dialog.getByRole('link', { name: 'Export JSON' })).toHaveAttribute('href', /\/api\/documents\/[a-f0-9]{32}\/export$/);
  await page.getByRole('button', { name: 'Edit values' }).click();
  await page.getByLabel('Invoice date', { exact: true }).fill('not a date');
  await page.getByLabel('Total', { exact: true }).fill('140');
  await page.getByRole('button', { name: 'Save corrections' }).click();
  await expect(page.getByText('Correction saved. Validation is up to date.')).toBeVisible();
  await expect(dialog.getByText(/were not valid and were left empty: Invoice date/)).toBeVisible();
  await page.getByRole('button', { name: 'Edit values' }).click();
  await page.getByLabel('Invoice date', { exact: true }).fill('2026-03-22');
  await page.getByRole('button', { name: 'Save corrections' }).click();
  await expect(dialog.getByText('Ready', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'History' }).click();
  await expect(page.getByText('Invoice corrected')).toHaveCount(2);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('mobile fits a 360px viewport and renders usable keyboard navigation', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Document workspace' })).toBeVisible();
  const layout = await page.evaluate(() => ({ width: innerWidth, documentWidth: document.documentElement.scrollWidth }));
  expect(layout.documentWidth).toBeLessThanOrEqual(layout.width);
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to workspace' })).toBeFocused();
  const navigation = page.getByRole('button', { name: 'Toggle workspace navigation' });
  await navigation.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('navigation', { name: 'Workspace' })).toBeVisible();
  await page.getByRole('navigation').getByRole('button', { name: 'Failed jobs' }).click();
  await expect(page.getByLabel('Filter by status')).toHaveValue('failed');
  await expect(navigation).toHaveAttribute('aria-expanded', 'false');
});
