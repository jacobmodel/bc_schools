// Re-test every "Check with district" link in registry/districts.yaml in a real browser.
// Usage: node scripts/check_locators.js   (exits 1 if any link fails; remove failing links rather than publish them)
const {chromium} = require('playwright'); const fs = require('fs'), path = require('path');
const y = fs.readFileSync(path.join(__dirname, '..', 'registry', 'districts.yaml'), 'utf8');
const links = [...y.matchAll(/- sd: (\d+)[\s\S]*?(?=\n- sd:|$)/g)].map(m => [m[1], (m[0].match(/\n\s+locator:\s*(\S+)/) || [])[1]]).filter(x => x[1]);
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36'});
  let bad = 0;
  for (const [sd, u] of links) {
    const pg = await ctx.newPage(); let ok = false, note = '';
    try {
      const r = await pg.goto(u, {timeout: 30000, waitUntil: 'domcontentloaded'}); await pg.waitForTimeout(1000);
      const txt = (await pg.locator('body').innerText()).toLowerCase();
      ok = r && r.status() < 400 && /locator|catchment|find your school|find a school|boundar/.test(txt);
      note = `${r && r.status()} ${await pg.title()}`;
    } catch (e) { note = e.message.split('\n')[0]; }
    if (!ok) bad++;
    console.log(`${ok ? 'OK  ' : 'FAIL'} SD${sd} ${u} — ${note.slice(0, 80)}`);
    await pg.close();
  }
  await b.close(); process.exit(bad ? 1 : 0);
})();
