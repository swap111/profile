// Render every ```mermaid block in blog_src/*.md to blog/fig/<stem>_fig<N>.svg (document order).
// Reuses mermaid + puppeteer-core installed in the LinkedIn drafts tools folder:
//   node tools/render_blog_figs.js            (from the profile repo root)
// LAB_TOOLS=<folder with node_modules> and CHROME=<browser exe> override the defaults.
const fs = require('fs'), path = require('path');
const { createRequire } = require('module');

const LAB_TOOLS = process.env.LAB_TOOLS || 'E:/S_Disk/linkedin_posts_innovations/tools';
const req = createRequire(path.join(LAB_TOOLS, 'package.json'));
const puppeteer = req('puppeteer-core');
const MERMAID = req.resolve('mermaid/dist/mermaid.min.js');
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';

const ROOT = path.resolve(__dirname, '..');
const SRC = path.join(ROOT, 'blog_src');
const OUT = path.join(ROOT, 'blog', 'fig');

function blocks(file) {
  const out = []; let cur = null;
  for (const l of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    if (cur === null && /^```mermaid\s*$/.test(l)) cur = [];
    else if (cur !== null && /^```\s*$/.test(l)) { out.push(cur.join('\n')); cur = null; }
    else if (cur !== null) cur.push(l);
  }
  return out;
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  for (const f of fs.readdirSync(OUT)) if (f.endsWith('.svg')) fs.unlinkSync(path.join(OUT, f));
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage();
  await page.setContent('<html><body><div id="c"></div></body></html>');
  await page.addScriptTag({ path: MERMAID });
  await page.evaluate(() => {
    // plain SVG <text> labels (no foreignObject) so the files work as <img> everywhere
    const opt = { useMaxWidth: true, htmlLabels: false };
    mermaid.initialize({
      startOnLoad: false, theme: 'base', securityLevel: 'strict', htmlLabels: false,
      fontFamily: 'Inter, Segoe UI, Arial, sans-serif',
      themeVariables: {
        primaryColor: '#fbf3e4', primaryBorderColor: '#b8862f', primaryTextColor: '#10204a',
        lineColor: '#1b3270', secondaryColor: '#e8eefb', tertiaryColor: '#f6f2ea',
        clusterBkg: '#f6f2ea', clusterBorder: '#d9c9a8', fontSize: '15px',
        actorBkg: '#fbf3e4', actorBorder: '#b8862f', noteBkgColor: '#fff6dc', noteBorderColor: '#d9b45a',
      },
      flowchart: opt, sequence: { useMaxWidth: true }, state: { useMaxWidth: true }, class: { useMaxWidth: true },
    });
  });
  let ok = 0, bad = 0;
  const files = fs.readdirSync(SRC).filter(f => f.endsWith('.md')).sort();
  for (const f of files) {
    const stem = path.basename(f, '.md');
    const bs = blocks(path.join(SRC, f));
    for (let i = 0; i < bs.length; i++) {
      const res = await page.evaluate(async (code, id) => {
        try { const { svg } = await mermaid.render(id, code); return { svg }; }
        catch (e) { return { err: String(e.message || e).split('\n')[0] }; }
      }, bs[i], `d${stem.replace(/\W/g, '')}${i}`);
      if (res.err) { bad++; console.log(`FAIL ${f} fig${i + 1}: ${res.err}`); continue; }
      let svg = res.svg.replace(/^<svg /, '<svg xmlns:xlink="http://www.w3.org/1999/xlink" ');
      if (!/xmlns="http:\/\/www\.w3\.org\/2000\/svg"/.test(svg)) svg = svg.replace(/^<svg /, '<svg xmlns="http://www.w3.org/2000/svg" ');
      fs.writeFileSync(path.join(OUT, `${stem}_fig${i + 1}.svg`), svg);
      ok++;
    }
  }
  console.log(`rendered=${ok} failed=${bad}`);
  await browser.close();
  process.exit(bad ? 1 : 0);
})();
