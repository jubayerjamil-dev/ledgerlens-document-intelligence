import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));
const workspace = join(root, 'workspace');
const samples = join(workspace, 'walkthrough-fixtures');

test('records the working document workspace', async ({ browser, baseURL }) => {
  test.skip(process.env.LEDGER_RECORD !== '1', 'Run only when recording the walkthrough');
  test.setTimeout(90_000);
  const context = await browser.newContext({
    baseURL, viewport: { width: 1280, height: 800 },
    recordVideo: { dir: join(workspace, 'recording'), size: { width: 1280, height: 800 } },
  });
  const page = await context.newPage();
  const pause = (milliseconds = 3500) => page.waitForTimeout(milliseconds);
  try {
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Document workspace' })).toBeVisible();
    await page.getByRole('button', { name: 'Upload files' }).hover();
    await pause(2400);
    await page.locator('input[type=file]').setInputFiles([
      'Freight-operations.pdf', 'March-invoice-register.csv', 'Accounts-Q1.xlsx',
      'Invoice-scan-107.png', 'Unreadable.pdf',
    ].map((name) => join(samples, name)));
    await expect(page.getByText('5 files added to the processing queue.')).toBeVisible();
    await pause();

    const register = page.getByRole('button', { name: /March-invoice-register/ }).first();
    await register.click();
    await expect(page.getByText('Subtotal plus tax does not match the total.')).toBeVisible();
    await expect(page.getByText('Cross-document verification')).toBeVisible();
    await page.getByText('Cross-document verification').scrollIntoViewIfNeeded();
    await pause(5100);
    await page.getByRole('button', { name: 'Edit values' }).click();
    await page.getByLabel('Total', { exact: true }).fill('110.00');
    await pause(2200);
    await page.getByRole('button', { name: 'Save corrections' }).click();
    await expect(page.getByText('Correction saved. Validation is up to date.')).toBeVisible();
    await page.getByText('Compared fields agree.').scrollIntoViewIfNeeded();
    await pause();
    await page.getByRole('button', { name: 'History' }).click();
    await expect(page.getByText('Invoice corrected')).toBeVisible();
    await pause();
    await page.getByRole('button', { name: 'Close document details' }).click();

    const search = page.getByRole('searchbox');
    await search.pressSequentially('LL-0101', { delay: 130 });
    await search.press('Enter');
    await expect(page.getByText('Results for “LL-0101”')).toBeVisible();
    await pause();
    await search.fill('');
    await page.getByRole('navigation').getByRole('button', { name: 'Failed jobs' }).click();
    await page.getByRole('button', { name: /Unreadable.pdf/ }).first().click();
    await expect(page.getByRole('button', { name: 'Retry processing' })).toBeVisible({ timeout: 20_000 });
    await pause();
    await page.getByRole('button', { name: 'Retry processing' }).click();
    await expect(page.getByText('The file was added back to the queue.')).toBeVisible();
    await pause();
  } finally {
    await context.close();
    await page.video().saveAs(join(workspace, 'walkthrough.webm'));
  }
});
