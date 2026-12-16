// Headless checks of the built app. Run: node tests/ui.test.js [dir ...]
//   default: dist/zealty-demo (the Claude artifact) and, if built, _site (the public website: python3 scripts/build_public.py)
// Leaflet comes from cdnjs in the page; set LEAFLET_DIR to a local leaflet/dist folder to serve it offline.
const { chromium } = require("playwright");
const http = require("http"), fs = require("fs"), path = require("path");
const REPO = path.resolve(__dirname, "..");
const DIRS = process.argv.slice(2).length ? process.argv.slice(2).map((d) => path.resolve(d))
  : [path.join(REPO, "dist/zealty-demo"), path.join(REPO, "_site")].filter((d) => fs.existsSync(path.join(d, "index.html")));
const LEAFLET = process.env.LEAFLET_DIR;
const OUT = path.join(REPO, "test-results"); fs.mkdirSync(OUT, { recursive: true });
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png" };
let fails = 0; const ok = (c, m) => { console.log((c ? "  ✅ " : "  ❌ ") + m); if (!c) fails++; };

function serve(root) {
  const srv = http.createServer((q, r) => {
    const p = path.join(root, decodeURIComponent(q.url.split("?")[0].split("#")[0]).replace(/\/$/, "/index.html"));
    if (!p.startsWith(root) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { r.writeHead(404); return r.end(); }
    r.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" }); fs.createReadStream(p).pipe(r);
  });
  return new Promise((res) => srv.listen(0, () => res(srv)));
}

// a known official catchment and a point inside it: Eastview Elementary (SD44 North Vancouver), at its school
const SCHOOL = { name: "Eastview", lat: 49.32493, lon: -123.039874 };

async function run(browser, dir, w, h) {
  const pub = fs.readFileSync(path.join(dir, "index.html"), "utf8").includes('data-public="1"');
  console.log(`\n${path.relative(REPO, dir)} ${w}x${h}${pub ? " (public)" : ""}`);
  const srv = await serve(dir), base = `http://localhost:${srv.address().port}/`;
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  await ctx.addInitScript(() => { try { localStorage.setItem("disc-ok", "1"); } catch (e) {} });
  const page = await ctx.newPage(); const errs = [], bad = [];
  page.on("pageerror", (e) => errs.push(e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errs.push(m.text()));
  page.on("response", (r) => r.url().startsWith(base) && r.status() >= 400 && bad.push(`${r.status()} ${r.url().slice(base.length)}`));
  await page.route(/fonts\.(googleapis|gstatic)\.com/, (r) => r.abort());
  if (LEAFLET) await page.route(/cdnjs\.cloudflare\.com\/ajax\/libs\/leaflet\/1\.9\.4\/(leaflet\.min\.(js|css)|images\/.*)$/, (r, q) => {
    const f = q.url().split("/1.9.4/")[1].replace("leaflet.min.", "leaflet.");
    r.fulfill({ path: path.join(LEAFLET, f), contentType: types[path.extname(f)] || "application/octet-stream" });
  });
  await page.goto(base, { waitUntil: "load" });
  await page.waitForFunction(() => { const A = window.__catchments; return A && A.IDX && A.S.feats.length > 0; }, null, { timeout: 30000 });
  ok(true, `index and first districts loaded (${await page.evaluate(() => __catchments.S.feats.length)} catchments)`);

  // zoom to the school: its district, the basemap and the detail tiles load and draw
  await page.evaluate(({ lat, lon }) => { __catchments.map.setView([lat, lon], 15, { animate: false }); }, SCHOOL);
  await page.waitForFunction(() => { const { S, REGS } = __catchments; return S.feats.some((f) => f.properties.sd === 44) && REGS.metro
    && REGS.metro.L.loc.getLayers().length > 0; }, null, { timeout: 30000 });
  const drawn = await page.evaluate(() => { const { REGS, catLayer } = __catchments;
    return { cats: catLayer.getLayers().length, loc: REGS.metro.L.loc.getLayers().length, bundles: Object.keys(REGS.metro.bund || {}).length }; });
  ok(drawn.cats > 0 && drawn.loc > 0, `catchments drawn (${drawn.cats}), detail tiles drawn (${drawn.loc} from ${drawn.bundles} bundle file(s))`);
  const geomOk = await page.evaluate(() => __catchments.S.feats.every((f) => f.geometry && Array.isArray(f.geometry.coordinates) && /Polygon/.test(f.geometry.type)));
  ok(geomOk, "every loaded catchment decoded to a GeoJSON polygon");

  // click inside the catchment: the card shows the school
  const pt = await page.evaluate(({ lat, lon }) => __catchments.map.latLngToContainerPoint([lat - 0.0008, lon]), SCHOOL);
  const box = await page.locator("#map").boundingBox();
  await page.mouse.click(box.x + pt.x, box.y + pt.y);
  await page.waitForFunction(() => document.querySelector("#card").classList.contains("show"), null, { timeout: 10000 });
  const card = (await page.textContent("#card")).replace(/\s+/g, " ");
  ok(card.includes(SCHOOL.name), `card: ${card.slice(0, 90)}`);
  ok(/Official/i.test(card) || await page.evaluate(() => { const s = __catchments.S.sel; return s && s.properties.quality === "official"; }), "selected catchment is official");

  // levels (close the card first: on a phone it covers the legend)
  await page.click("#cx");
  await page.waitForFunction(() => !document.querySelector("#card").classList.contains("show"), null, { timeout: 5000 });
  for (const [lv, label] of [["middle", "Middle"], ["secondary", "Secondary"], ["french", "French"], ["elementary", "Elementary"]]) {
    await page.click(`#legend button[data-lv=${lv}]`);
    await page.waitForFunction((lv) => { const { S, catLayer } = __catchments; return S.level === lv && S.feats.length > 0 && catLayer.getLayers().length > 0; }, lv, { timeout: 20000 });
    const n = await page.evaluate(() => __catchments.catLayer.getLayers().length);
    ok(true, `${label} level: ${n} catchments on the map`);
  }

  // real-estate parts: shown in the artifact, hidden on the public site
  const st = await page.isVisible("#st");
  ok(pub ? !st : st, `connector button ${st ? "visible" : "hidden"}`);
  if (pub) {
    const reVisible = await page.evaluate(() => [...document.querySelectorAll(".re")].filter((e) => e.offsetParent !== null).length);
    ok(reVisible === 0, `no real-estate element visible (${reVisible})`);
  }
  await page.screenshot({ path: path.join(OUT, `app-${pub ? "public" : "artifact"}-${w}.png`) });
  ok(bad.length === 0, `no failed requests${bad.length ? ": " + bad.join(", ") : ""}`);
  ok(errs.length === 0, `no console errors${errs.length ? ": " + errs.join(" | ") : ""}`);
  await ctx.close(); srv.close();
}

(async () => {
  if (!DIRS.length) { console.log("nothing to test: build dist/zealty-demo first"); process.exit(1); }
  const browser = await chromium.launch();
  for (const dir of DIRS) for (const [w, h] of [[1400, 900], [400, 860]]) {
    try { await run(browser, dir, w, h); } catch (e) { ok(false, `${path.relative(REPO, dir)} ${w}: ${e.message.split("\n")[0]}`); }
  }
  await browser.close();
  console.log(fails ? `\n${fails} FAILED` : "\nALL PASSED"); process.exit(fails ? 1 : 0);
})();
