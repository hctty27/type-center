// Browser regression tests for the real embedded UI assets, without a backend.
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const fs = require('node:fs');
let browser;
before(async () => { browser = await chromium.launch({ headless: true }); });
after(async () => { await browser?.close(); });
const html = fs.readFileSync('web/index.html', 'utf8');
const app = fs.readFileSync('web/app.js', 'utf8');
const css = fs.readFileSync('web/style.css', 'utf8');

async function fixture() {
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await page.route('http://type-center.test/**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/') return route.fulfill({ contentType: 'text/html', body: html });
    if (path === '/app.js') return route.fulfill({ contentType: 'application/javascript', body: app });
    if (path === '/style.css') return route.fulfill({ contentType: 'text/css', body: css });
    if (path === '/api/v1/series') return route.fulfill({ json: { items: [{code:'x',name:'X系列',status:'ACTIVE'},{code:'fs',name:'封神系列',status:'ACTIVE'}] } });
    return route.fulfill({ json: { items: [], total: 0 } });
  });
  await page.goto('http://type-center.test/?series=x');
  await page.locator('#seriesSelect-trigger:not([disabled])').waitFor();
  return page;
}
test('all native selects are enhanced and selected values stay synchronized', async () => {
  const page = await fixture();
  try {
    assert.equal(await page.locator('.select-trigger').count(), 6);
    assert.equal(await page.locator('#seriesSelect-trigger').innerText(), 'X系列');
    const trigger = page.locator('#namespacePageSize-trigger');
    await trigger.click();
    await page.locator('#namespacePageSize-menu [role=option]').filter({hasText:/^50$/}).click();
    assert.equal(await page.locator('#namespacePageSize').inputValue(), '50');
    assert.equal(await trigger.innerText(), '50');
    assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
    await page.locator('#seriesSelect-trigger').click();
    await page.locator('#seriesSelect-menu [role=option]').filter({hasText:'封神系列'}).click();
    await page.waitForURL('**/?series=fs');
    await page.locator('#seriesSelect-trigger:not([disabled])').waitFor();
    assert.equal(await page.locator('#seriesSelect-trigger').innerText(), '封神系列');
  } finally { await page.close(); }
});
test('keyboard, dismissal, modal disabled state and viewport-safe menu', async () => {
  const page = await fixture();
  try {
    const trigger = page.locator('#namespacePageSize-trigger');
    await trigger.focus();
    await page.keyboard.press('Enter');
    await page.keyboard.press('End');
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#namespacePageSize').inputValue(), '100');
    await page.keyboard.press('Enter');
    const menu = page.locator('#namespacePageSize-menu');
    const bounds = await menu.boundingBox();
    assert.ok(bounds.y >= 0 && bounds.y + bounds.height <= 720);
    await page.keyboard.press('Escape');
    assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
    await trigger.click();
    await page.locator('#searchInput').click();
    assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
    await page.locator('#editSeriesButton').click();
    assert.equal(await page.locator('#seriesStatus-trigger').isDisabled(), true);
    await page.locator('#cancelSeriesButton').click();
    await page.locator('#seriesSelect-trigger').click();
    await page.locator('#seriesSelect-menu [role=option]').filter({hasText:'封神系列'}).click();
    await page.waitForURL('**/?series=fs');
    await page.locator('#editSeriesButton:not([disabled])').click();
    const status = page.locator('#seriesStatus-trigger');
    await status.click();
    await page.locator('#seriesStatus-menu [role=option]').filter({hasText:'停用'}).click();
    assert.equal(await page.locator('#seriesStatus').inputValue(), 'DEPRECATED');
    assert.equal(await status.innerText(), '停用');
    await status.click();
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#seriesDialog').evaluate(d => d.open), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight), true);
  } finally { await page.close(); }
});
