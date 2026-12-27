import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';

// Real-browser smoke test for the SkillDock web console.
//
//   npm install playwright-core        # or point PLAYWRIGHT_CORE at an existing install
//   SKILLDOCK_URL=http://127.0.0.1:8787 \
//   CHROME_PATH="/path/to/chrome" \     # optional; otherwise Playwright's own Chromium is used
//   SKILLDOCK_SCREENSHOTS=docs/screenshots \
//   node tests/e2e/browser_smoke.mjs
//
// Without SKILLDOCK_SCREENSHOTS screenshots go to the OS temp directory.
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');

const BASE = (process.env.SKILLDOCK_URL || 'http://127.0.0.1:8787').replace(/\/$/, '');
const SHOTS = process.env.SKILLDOCK_SCREENSHOTS || path.join(os.tmpdir(), 'skilldock-e2e-shots');
mkdirSync(SHOTS, { recursive: true });

const results = [];
const errors = [];
function check(name, condition, detail = '') {
  results.push({ name, ok: Boolean(condition), detail: String(detail).slice(0, 220) });
  console.log((condition ? 'PASS ' : 'FAIL ') + name + (detail ? ' — ' + String(detail).slice(0, 160) : ''));
}

const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || undefined,
  headless: true,
  args: ['--no-sandbox', '--disable-gpu'],
});

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, deviceScaleFactor: 1 });
  await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: BASE });
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push('console: ' + msg.text()); });
  page.on('pageerror', (err) => errors.push('pageerror: ' + err.message));
  page.on('requestfailed', (req) => { if (!req.url().includes('favicon')) errors.push('requestfailed: ' + req.url()); });

  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded', timeout: 90000 });
  await page.waitForSelector('.skill-card', { timeout: 120000 });
  await page.waitForFunction(() => document.querySelectorAll('.skill-card').length === 12, null, { timeout: 60000 });
  check('title', (await page.title()).includes('SkillDock'), await page.title());
  check('h1', (await page.locator('h1').innerText()).includes('Agent'), await page.locator('h1').innerText());
  check('12 cards', (await page.locator('.skill-card').count()) === 12);
  check('count pill', (await page.locator('#library-count').innerText()).trim() === '12');
  check('5 filter chips', (await page.locator('.filter-chip').count()) === 5);
  check('6 connect tabs', (await page.locator('.connect-tab').count()) === 6);
  check('version shown', (await page.locator('#footer-version').innerText()).includes('1.0.0'));
  check('hero file download link', (await page.locator('.header-download').getAttribute('href')) === '/api/export');

  await page.waitForTimeout(350);
  await page.screenshot({ path: path.join(SHOTS, '01-hero.png') });
  await page.locator('#library').scrollIntoViewIfNeeded();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(SHOTS, '02-library.png') });

  // open the first skill
  await page.locator('.skill-card').first().click();
  await page.waitForSelector('#dialog-prose h1');
  check('dialog opened', await page.locator('#skill-dialog').evaluate((d) => d.open));
  check('dialog title', (await page.locator('#dialog-title').innerText()).trim() === '会议纪要', await page.locator('#dialog-title').innerText());
  check('dialog prose rendered', (await page.locator('#dialog-prose h2').count()) >= 4, String(await page.locator('#dialog-prose h2').count()));
  check('dialog prose has code template', (await page.locator('#dialog-prose pre').count()) >= 1, String(await page.locator('#dialog-prose pre').count()));
  check('supporting file listed', (await page.locator('#dialog-files a').count()) === 1, await page.locator('#dialog-files').innerText());
  const cmd = (await page.locator('#install-command').innerText()).trim();
  check('install command', cmd.includes('python -m skilldock install meeting-notes') && cmd.includes('--agent universal'), cmd);
  await page.selectOption('#dialog-agent', 'claude');
  check('install command updates', (await page.locator('#install-command').innerText()).includes('--agent claude'));
  await page.locator('#copy-install').click();
  await page.waitForTimeout(250);
  const clip = await page.evaluate(() => navigator.clipboard.readText());
  check('copy install command writes clipboard', clip === (await page.locator('#install-command').innerText()).trim(), clip);
  check('toast visible', await page.locator('#toast.show').count() === 1, await page.locator('#toast').innerText());
  await page.waitForTimeout(150);
  await page.screenshot({ path: path.join(SHOTS, '03-skill-detail.png') });

  // copy raw
  await page.locator('#copy-raw').click();
  await page.waitForTimeout(200);
  const rawClip = await page.evaluate(() => navigator.clipboard.readText());
  check('copy raw markdown', rawClip.replace(/\r\n/g, '\n').startsWith('---\nname: meeting-notes'), rawClip.slice(0, 40));

  // scroll within dialog to verify no layout issue / table visible
  await page.locator('#dialog-prose pre').first().scrollIntoViewIfNeeded();
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS, '04-dialog-template.png') });

  await page.locator('#dialog-close').click();
  await page.waitForFunction(() => !document.querySelector('#skill-dialog').open && !document.body.classList.contains('modal-open'));
  check('dialog closed restores body', !(await page.evaluate(() => document.body.classList.contains('modal-open'))));
  check('focus restored to card', await page.evaluate(() => document.activeElement && document.activeElement.classList.contains('skill-card')));

  // search
  await page.locator('#search-input').fill('合同 风险 审阅');
  await page.waitForFunction(() => document.querySelectorAll('.skill-card').length === 1);
  check('search 合同 returns contract-review', (await page.locator('.skill-card').getAttribute('data-skill')) === 'contract-review');
  check('filtered count pill', (await page.locator('#library-count').innerText()).includes('/'), await page.locator('#library-count').innerText());
  await page.locator('#library').scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, '05-search.png') });
  await page.locator('#search-input').fill('zzzz-no-such-skill');
  await page.waitForFunction(() => !document.querySelector('#empty-state').hidden);
  check('empty state shown', (await page.locator('#empty-state').innerText()).includes('没有找到'));
  await page.locator('#clear-filters').click();
  await page.waitForFunction(() => document.querySelectorAll('.skill-card').length === 12);
  check('clear filters restores 12', (await page.locator('#search-input').inputValue()) === '');

  // category filter
  await page.locator('.filter-chip[data-category="沟通表达"]').click();
  await page.waitForFunction(() => document.querySelectorAll('.skill-card').length === 4);
  check('category filter 4 cards', await page.locator('.filter-chip[data-category="沟通表达"]').getAttribute('aria-pressed') === 'true');
  await page.locator('.filter-chip[data-category=""]').click();
  await page.waitForFunction(() => document.querySelectorAll('.skill-card').length === 12);

  // keyboard shortcut "/" focuses search
  await page.locator('body').click({ position: { x: 5, y: 5 } });
  await page.keyboard.press('/');
  check('slash focuses search', await page.evaluate(() => document.activeElement && document.activeElement.id === 'search-input'));
  await page.locator('#search-input').fill('');
  await page.keyboard.press('Escape');

  // connect tabs
  await page.locator('#connect').scrollIntoViewIfNeeded();
  await page.locator('[data-tab="claude"]').click();
  const claudeCode = await page.locator('#connect-content pre code').innerText();
  check('claude tab code', claudeCode.includes('claude mcp add --transport http skilldock') && claudeCode.includes(`${BASE}/mcp`), claudeCode);
  await page.locator('#connect-content .copy-btn').click();
  await page.waitForTimeout(250);
  const connectClip = await page.evaluate(() => navigator.clipboard.readText());
  check('connect copy button', connectClip.includes('claude mcp add'), connectClip);
  await page.locator('[data-tab="mcp"]').click();
  const mcpCode = await page.locator('#connect-content pre code').innerText();
  check('mcp tab JSON valid with url', (() => { try { const j = JSON.parse(mcpCode); return j.mcpServers.skilldock.url === BASE + '/mcp'; } catch { return false; } })(), mcpCode);
  await page.waitForTimeout(2400);
  await page.screenshot({ path: path.join(SHOTS, '06-connect.png') });

  // keyboard nav on tabs
  await page.locator('[data-tab="mcp"]').focus();
  await page.keyboard.press('ArrowDown');
  check('arrow key moves tab', (await page.locator('.connect-tab[aria-selected="true"]').getAttribute('data-tab')) === 'claude');

  await page.locator('#api').scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, '07-api.png') });

  // desktop full page
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS, '00-fullpage.png'), fullPage: true });

  // --------------------------------------------------------------- mobile
  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mpage = await mobile.newPage();
  mpage.setDefaultTimeout(60000);
  mpage.on('console', (msg) => { if (msg.type() === 'error') errors.push('mobile console: ' + msg.text()); });
  mpage.on('pageerror', (err) => errors.push('mobile pageerror: ' + err.message));
  await mpage.goto(BASE + '/', { waitUntil: 'domcontentloaded', timeout: 90000 });
  await mpage.waitForFunction(() => document.querySelectorAll('.skill-card').length === 12, null, { timeout: 120000 });
  await mpage.waitForTimeout(500);
  const overflow = await mpage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check('mobile no horizontal overflow', overflow <= 1, 'delta=' + overflow);
  const mobileLayout = await mpage.evaluate(() => {
    const btn = document.querySelector('.hero-actions .btn').getBoundingClientRect();
    const lede = document.querySelector('.lede').getBoundingClientRect();
    const terminal = document.querySelector('.terminal').getBoundingClientRect();
    return { btnRight: btn.right, ledeRight: lede.right, terminalW: terminal.width, innerWidth: window.innerWidth };
  });
  check('mobile hero content fits viewport', mobileLayout.btnRight <= mobileLayout.innerWidth && mobileLayout.ledeRight <= mobileLayout.innerWidth, JSON.stringify(mobileLayout));
  check('mobile terminal fills hero column', mobileLayout.terminalW >= mobileLayout.innerWidth - 60, JSON.stringify(mobileLayout));
  await mpage.screenshot({ path: path.join(SHOTS, '08-mobile-hero.png') });
  await mpage.locator('#library').scrollIntoViewIfNeeded();
  await mpage.waitForTimeout(500);
  await mpage.screenshot({ path: path.join(SHOTS, '09-mobile-library.png') });
  await mpage.locator('.skill-card').first().click();
  await mpage.waitForSelector('#dialog-prose h1', { timeout: 60000 });
  await mpage.waitForTimeout(250);
  const dlg = await mpage.locator('#skill-dialog').boundingBox();
  check('mobile dialog within viewport', dlg.x >= 0 && dlg.y >= 0 && dlg.width <= 390 && dlg.height <= 844, JSON.stringify(dlg));
  const dlgOverflow = await mpage.evaluate(() => document.querySelector('#skill-dialog .dialog-panel').scrollWidth - document.querySelector('#skill-dialog .dialog-panel').clientWidth);
  check('mobile dialog no horizontal overflow', dlgOverflow <= 1, 'delta=' + dlgOverflow);
  await mpage.screenshot({ path: path.join(SHOTS, '10-mobile-dialog.png') });
  await mpage.locator('#dialog-prose pre').first().scrollIntoViewIfNeeded();
  await mpage.waitForTimeout(250);
  await mpage.screenshot({ path: path.join(SHOTS, '11-mobile-dialog-template.png') });
  const bodyOverflow = await mpage.evaluate(() => {
    const db = document.querySelector('#dialog-body');
    return db.scrollWidth - db.clientWidth;
  });
  check('mobile dialog body no horizontal overflow', bodyOverflow <= 1, 'delta=' + bodyOverflow);
  await mpage.locator('#dialog-close').click();
  await mobile.close();
  await context.close();
} finally {
  await browser.close();
}

const failed = results.filter((r) => !r.ok);
console.log('\nSUMMARY total=' + results.length + ' passed=' + (results.length - failed.length) + ' failed=' + failed.length + ' errors=' + errors.length);
if (errors.length) console.log('ERRORS:\n' + errors.join('\n'));
if (failed.length) console.log('FAILED:\n' + failed.map((f) => f.name + ' ' + f.detail).join('\n'));
process.exit(failed.length || errors.length ? 1 : 0);
