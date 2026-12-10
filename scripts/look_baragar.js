// Ordinary labelled screenshots of a district's Baragar viewer (one per layer), to read option-area labels by eye.
// Usage: node scripts/look_baragar.js BC33 OUTDIR [width height]
const {chromium} = require('playwright'); const fs = require('fs');
const [code, out, w = '1800', h = '1400'] = process.argv.slice(2);
const V = process.env.VENDOR || '/tmp/claude-0/s/970242199192/scratchpad/di_vendor/';
(async () => {
  fs.mkdirSync(out, {recursive: true});
  const b = await chromium.launch(); const p = await b.newPage({viewport: {width: +w, height: +h}});
  const lib = (re, f, t) => p.route(re, r => r.fulfill({path: V + f, contentType: t}));
  await lib(/cdnjs.*leaflet\.js/, 'leaflet-1.7.1/package/dist/leaflet.js', 'text/javascript');
  await lib(/cdnjs.*leaflet\.css/, 'leaflet-1.7.1/package/dist/leaflet.css', 'text/css');
  await lib(/cdnjs.*jquery\.min\.js/, 'jquery-3.6.0/package/dist/jquery.min.js', 'text/javascript');
  await lib(/cdnjs.*jquery-ui\.min\.js/, 'jquery-ui-dist-1.12.1/package/jquery-ui.min.js', 'text/javascript');
  await lib(/cdnjs.*jquery-ui\.min\.css/, 'jquery-ui-dist-1.12.1/package/jquery-ui.min.css', 'text/css');
  await p.route(/gstatic|googleapis|google-analytics|googletagmanager|tile\.openstreetmap/, r => r.abort());
  await p.goto(`https://boundaries.districtintelligence.com/event/page.webGisPublic/DistrictCode/${code}`, {waitUntil: 'domcontentloaded'});
  await p.waitForTimeout(8000);
  const layers = await p.locator('select[name="DistrictMapLayer"] option').evaluateAll(o => o.map(x => [x.value, x.textContent.trim()]));
  for (const [v, name] of layers) {
    await p.selectOption('select[name="DistrictMapLayer"]', v); await p.waitForTimeout(7000);
    await p.locator('#mapDiv').screenshot({path: `${out}/look_${v}.png`}); console.log(code, v, name);
  }
  await b.close();
})();
