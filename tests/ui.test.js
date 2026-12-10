// Headless UI checks (§8). Run: node tests/ui.test.js  [PRIVATE=1 to test dist/private/index.html]
const { chromium } = require("playwright");
const http = require("http"), fs = require("fs"), path = require("path");
const ROOT = path.resolve(__dirname, "..", process.env.PRIVATE ? "dist/private" : "site");
const OUT = path.resolve(__dirname, "..", "test-results"); fs.mkdirSync(OUT, { recursive: true });
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".geojson": "application/json" };
const srv = http.createServer((q, r) => { const p = path.join(ROOT, decodeURIComponent(q.url.split("?")[0].split("#")[0]).replace(/\/$/, "/index.html"));
  if (!p.startsWith(ROOT) || !fs.existsSync(p)) { r.writeHead(404); return r.end(); } r.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" }); fs.createReadStream(p).pipe(r); });
let fails = 0; const ok = (c, m) => { console.log((c ? "  ✅ " : "  ❌ ") + m); if (!c) fails++; };
(async () => {
  await new Promise((r) => srv.listen(8765, r));
  const browser = await chromium.launch();
  for (const [w, h] of [[1400, 900], [400, 860], [360, 780]]) for (const theme of ["light", "dark"]) {
    console.log(`\n${w}px ${theme}`);
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: theme, deviceScaleFactor: 1 });
    const page = await ctx.newPage(); const errs = [];
    page.on("pageerror", (e) => errs.push(e.message));
    page.on("console", (m) => m.type() === "error" && !/Failed to load resource|ERR_|net::/.test(m.text()) && errs.push(m.text()));
    await page.route(/cartocdn|tile\.openstreetmap|openstreetmap\.org\/search|nominatim/, (r) => r.abort());
    await page.goto("http://localhost:8765/#sd45~p80", { waitUntil: "load" });
    await page.waitForFunction(() => document.querySelector("#finding").textContent.includes("West Vancouver"), null, { timeout: 15000 });
    const h1 = await page.textContent("#finding"); ok(/top 6%/.test(h1), `finding: ${h1.trim()}`);
    const tiles = await page.textContent("#tiles"); ok(/94th/.test(tiles), "SD45 median catchment percentile 94th");
    ok((await page.textContent("#tiles")).includes("Traced"), "quality label shown (traced)");
    await page.fill("#addrBox", "49.3349,-123.1500"); await page.click("#addrForm button");
    await page.waitForSelector("#pinCard:not([hidden]) .warn, #pinCard:not([hidden]) p", { timeout: 10000 });
    const pin = await page.textContent("#pinCard");
    ok(/Ridgeview/.test(pin) && /Hollyburn/.test(pin) && /approximate boundary/.test(pin), `pin: ${pin.replace(/\s+/g, " ").slice(0, 150)}`);
    const m = /~(\d+) m from Hollyburn/.exec(pin); ok(m && Math.abs(+m[1] - 60) <= 20, `edge distance ≈ 60 m (got ${m && m[1]})`);
    await page.selectOption("#districtSel", "44"); await page.waitForTimeout(400);
    ok(/77th/.test(await page.textContent("#tiles")), "SD44 median catchment percentile 77th");
    ok((await page.textContent("#tiles")).includes("Official"), "quality label shown (official)");
    const sw = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    ok(sw <= 0, `no horizontal scroll (overflow ${sw}px)`);
    const leg = await page.$eval("#legend", (e) => { const r = e.getBoundingClientRect(); return { w: r.width, h: r.height, vis: getComputedStyle(e).visibility }; });
    ok(leg.w > 100 && leg.vis === "visible", `legend visible ${Math.round(leg.w)}×${Math.round(leg.h)}`);
    // refresh dialog + command
    await page.evaluate(() => (location.hash = "#sd44-highland-carisbrooke")); await page.waitForTimeout(600);
    await page.fill("#minBeds", "3"); await page.fill("#maxPrice", "2600000");
    await page.click("#refreshBtn"); const cmd = await page.inputValue("#cmdText");
    ok(cmd === "/refresh-listings area=sd44:HIGHLAND,CARISBROOKE type=HSE beds>=3 price<=2600000", `command: ${cmd}`);
    await page.click("#refreshDlg button[value=close]");
    await page.screenshot({ path: `${OUT}/ui-${w}-${theme}.png`, fullPage: false });
    ok(errs.length === 0, `no page errors${errs.length ? ": " + errs.join(" | ") : ""}`);
    await ctx.close();
  }
  await browser.close(); srv.close();
  console.log(fails ? `\n${fails} FAILED` : "\nALL PASSED"); process.exit(fails ? 1 : 0);
})();
