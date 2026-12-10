// Screenshot a district's public Baragar "School Boundaries" viewer, one image per catchment layer, for
// scripts/trace_raster_map.py. Uses only what a visitor sees: the rendered map, plus the street-tile grid's
// positions to place it. Never reads or decodes the page's map data.
// Usage: node scripts/shoot_baragar.js BC33 OUTDIR [SIZE_PX]
const {chromium} = require('playwright'); const fs = require('fs');
const [code, out, size = '7000'] = process.argv.slice(2); const S = +size;
const V = process.env.VENDOR || '/tmp/claude-0/s/970242199192/scratchpad/di_vendor/';
(async () => {
  fs.mkdirSync(out, {recursive: true});
  const b = await chromium.launch(); const p = await b.newPage({viewport: {width: S + 1600, height: S + 700}});
  const lib = (re, f, t) => p.route(re, r => r.fulfill({path: V + f, contentType: t}));
  await lib(/cdnjs.*leaflet\.js/, 'leaflet-1.7.1/package/dist/leaflet.js', 'text/javascript');
  await lib(/cdnjs.*leaflet\.css/, 'leaflet-1.7.1/package/dist/leaflet.css', 'text/css');
  await lib(/cdnjs.*jquery\.min\.js/, 'jquery-3.6.0/package/dist/jquery.min.js', 'text/javascript');
  await lib(/cdnjs.*jquery-ui\.min\.js/, 'jquery-ui-dist-1.12.1/package/jquery-ui.min.js', 'text/javascript');
  await lib(/cdnjs.*jquery-ui\.min\.css/, 'jquery-ui-dist-1.12.1/package/jquery-ui.min.css', 'text/css');
  await p.route(/gstatic|googleapis|google-analytics|googletagmanager|tile\.openstreetmap/, r => r.abort());
  // a bigger map box before the page builds its map, so it fits the district at a closer zoom
  const URL = `https://boundaries.districtintelligence.com/event/page.webGisPublic/DistrictCode/${code}`;
  const SEL = `select[name="${process.env.SELECT || 'DistrictMapLayer'}"]`;  // Kamloops picks maps by grade: SELECT=DistrictMapLayerGrade
  const PROGRAM = process.env.PROGRAM;  // e.g. "French Immersion"
  const open = async () => {
    await p.goto(URL, {waitUntil: 'domcontentloaded'}); await p.waitForTimeout(8000);
    if (PROGRAM) {
      const v = await p.locator('select[name="DistrictMapLayerProgram"] option').evaluateAll((o, t) => (o.find(x => x.textContent.trim() === t) || {}).value, PROGRAM);
      if (!v) throw new Error('no program ' + PROGRAM);
      await p.selectOption('select[name="DistrictMapLayerProgram"]', v, {force: true}); await p.waitForTimeout(8000);
    }
  };
  await open();
  // a bigger map box and no labels or markers (page styling only), then a window resize so the map re-measures
  // itself; again after each layer switch, which reloads the page
  const prep = async () => {
    await p.addStyleTag({content: `.row{max-width:none!important} #mapDiv{width:${S}px!important;height:${S}px!important;max-width:none!important}
      ${process.env.LABELS ? '' : '.leaflet-marker-pane,.leaflet-tooltip-pane,.leaflet-shadow-pane,'}.leaflet-control-container,.leaflet-popup-pane{display:none!important}`});
    await p.evaluate(() => window.dispatchEvent(new Event('resize'))); await p.waitForTimeout(2500);
  };
  const fill = async () => {
  // like a visitor: zoom in (double-click) and drag the district to the middle until it fills the view
  await p.evaluate(() => window.dispatchEvent(new Event('resize'))); await p.waitForTimeout(1500);
  const ext = () => p.evaluate(() => { const c = document.querySelector('.leaflet-container').getBoundingClientRect(); let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const e of document.querySelectorAll('.leaflet-overlay-pane path')) { const r = e.getBoundingClientRect(); if (!r.width) continue;
      x0 = Math.min(x0, r.left); y0 = Math.min(y0, r.top); x1 = Math.max(x1, r.right); y1 = Math.max(y1, r.bottom); }
    return {x0, y0, x1, y1, cx: c.left + c.width / 2, cy: c.top + c.height / 2}; });
  for (let i = 0; i < 6; i++) {
    let e = await ext();
    const drag = async () => { e = await ext(); await p.mouse.move((e.x0 + e.x1) / 2, (e.y0 + e.y1) / 2); await p.mouse.down();
      await p.mouse.move(e.cx, e.cy, {steps: 25}); await p.mouse.up(); await p.waitForTimeout(2500); };
    await drag(); e = await ext();
    if (Math.max(e.x1 - e.x0, e.y1 - e.y0) > 0.45 * S) break;
    await p.mouse.dblclick(e.cx, e.cy); await p.waitForTimeout(3500);
  }
    const e = await ext(); console.log('  district on screen', Math.round(e.x1 - e.x0), 'x', Math.round(e.y1 - e.y0), 'px');
  };
  const grid = () => p.evaluate(() => { const c = document.querySelector('.leaflet-container').getBoundingClientRect();
    return [...document.querySelectorAll('img.leaflet-tile')].map(i => { const r = i.getBoundingClientRect(); return [i.getAttribute('src'), r.x - c.x, r.y - c.y, r.width]; }); });
  const toScreen = async (lon, lat) => {  // a place's position on screen, from the street-tile grid
    const v = await grid(); const [, z, tx, ty] = v[0][0].match(/\/(\d+)\/(\d+)\/(\d+)\.png/).map(Number); const n = 2 ** z;
    const gx = (lon + 180) / 360 * n, la = lat * Math.PI / 180, gy = (1 - Math.log(Math.tan(la) + 1 / Math.cos(la)) / Math.PI) / 2 * n;
    const c = await p.locator('.leaflet-container').first().boundingBox();
    return [c.x + v[0][1] + (gx - tx) * v[0][3], c.y + v[0][2] + (gy - ty) * v[0][3], c];
  };
  // DETAIL="lon,lat;lon,lat": after the whole-district shot, closer shots (two zoom steps) centred on each place
  const DETAIL = (process.env.DETAIL || '').split(';').filter(Boolean).map(t => t.split(',').map(Number));
  const STEPS = +(process.env.DETAIL_STEPS || 2);
  const layers = await p.locator(SEL + ' option').evaluateAll(o => o.map(x => [x.value, x.textContent.trim()]));
  const meta = [];
  const ONLY = process.env.LAYERS ? process.env.LAYERS.split('|') : null;  // LAYERS="Grades K-3|Grades 8-9": just these
  for (const [v, name] of layers.filter(([, nm]) => !ONLY || ONLY.includes(nm))) {
    if (DETAIL.length) { await open(); await prep(); }
    await p.selectOption(SEL, v); await p.waitForTimeout(8000); await prep(); await fill();
    const m = p.locator('.leaflet-container').first();
    const view = await p.evaluate(() => { const c = document.querySelector('.leaflet-container').getBoundingClientRect();
      return [...document.querySelectorAll('img.leaflet-tile')].map(i => { const r = i.getBoundingClientRect(); return [i.getAttribute('src'), r.x - c.x, r.y - c.y, r.width]; }); });
    await m.screenshot({path: `${out}/${process.env.LABELS ? 'lab_' : ''}${v}.png`});
    if (!process.env.LABELS) fs.writeFileSync(`${out}/${v}.view.json`, JSON.stringify(view));
    for (const [j, [lon, lat]] of DETAIL.entries()) {
      for (let k = 0; k < STEPS; k++) { const [x, y] = await toScreen(lon, lat); await p.mouse.dblclick(x, y); await p.waitForTimeout(5000); }
      const [x, y, c] = await toScreen(lon, lat); await p.mouse.move(x, y); await p.mouse.down();
      await p.mouse.move(c.x + c.width / 2, c.y + c.height / 2, {steps: 25}); await p.mouse.up(); await p.waitForTimeout(3000);
      // make the map redraw the whole box: a resize, then a 2-pixel nudge (its renderer only updates on a move)
      await p.evaluate(() => window.dispatchEvent(new Event('resize'))); await p.waitForTimeout(2000);
      await p.mouse.move(c.x + c.width / 2, c.y + c.height / 2); await p.mouse.down(); await p.mouse.move(c.x + c.width / 2 + 2, c.y + c.height / 2 + 2, {steps: 4}); await p.mouse.up();
      await p.waitForTimeout(+(process.env.DETAIL_WAIT || 5000));
      const tag = `${v}_d${j + 1}`;
      await m.screenshot({path: `${out}/${process.env.LABELS ? 'lab_' : ''}${tag}.png`});
      if (!process.env.LABELS) fs.writeFileSync(`${out}/${tag}.view.json`, JSON.stringify(await grid()));
      console.log('  detail', tag, 'zoom', (await grid())[0][0].match(/\/(\d+)\/\d+\/\d+\.png/)[1]);
      await open(); await prep();  // back to the whole district
      await p.selectOption(SEL, v); await p.waitForTimeout(8000); await prep(); await fill();
    }
    meta.push({layer: v, name, tiles: view.length, box: await m.boundingBox()});
    console.log(code, v, name, view.length ? view[0][0].match(/\/(\d+)\/\d+\/\d+\.png/)[1] : 'no tiles', JSON.stringify(await m.boundingBox()));
  }
  if (!process.env.LABELS) fs.writeFileSync(`${out}/layers.json`, JSON.stringify(meta));
  await b.close();
})();
