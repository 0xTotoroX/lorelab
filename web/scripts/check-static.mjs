import { readFileSync, readdirSync, statSync, writeFileSync, mkdirSync } from 'node:fs';
import { Script, runInNewContext } from 'node:vm';
import { stripTypeScriptTypes } from 'node:module';
import assert from 'node:assert/strict';
const html = readFileSync('dist/lorelab-settings.html', 'utf8');
const css = readFileSync('src/settings/settings.css', 'utf8');
const responsive = readFileSync('src/settings/responsive.css', 'utf8');
const unified = readFileSync('src/settings/unified.css', 'utf8');
const themeTokens = readFileSync('src/settings/obsidian-tokens.css', 'utf8');
const checks = [], contrasts = [];
const pass = (label, fn) => { fn(); checks.push(label); console.log('PASS', label); };
pass('独立 HTML 完整内嵌资源，脚本语法有效且位于 root 后', () => {
  assert(!/<script[^>]+src=|<link[^>]+rel="stylesheet"|<img[^>]+src="https?:|type="module"/i.test(html));
  const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  assert.equal(scripts.length, 1); new Script(scripts[0][1]);
  assert(html.indexOf('<div id="root"></div>') < html.indexOf('<script>'));
  assert(!html.includes('/@vite/client')); assert(html.includes('配置与运行管理'));
});
pass('Vite 源入口位于 src，dist 配套相对资源', () => {
  const config = readFileSync('vite.config.ts', 'utf8');
  assert(/root:\s*["']src["']/.test(config));
  assert(/outDir:\s*["']\.\.\/dist["']/.test(config));
  assert(/base:\s*["']\.\/["']/.test(config));
});
function files(dir) { return readdirSync(dir).flatMap(n => { const p = `${dir}/${n}`; return statSync(p).isDirectory() ? files(p) : [p]; }); }
pass('真实设置与运行请求分别集中在同源接口', () => {
  const code=files('src/settings').filter(p=>/\.tsx?$/.test(p)&&!p.endsWith('/api.ts')).map(p=>readFileSync(p,'utf8')).join('\n');
  assert(!/\bfetch\s*\(|new XMLHttpRequest|localStorage\.|sessionStorage\.|indexedDB\.|FileReader|child_process/.test(code));
  const api=readFileSync('src/settings/api.ts','utf8');
  assert(api.includes('X-LoreLab-Token')); assert(api.includes('revision: current.revision')); assert(!/https?:\/\//.test(api));
  const runs=readFileSync('src/settings/runs/api.ts','utf8'); assert(runs.includes("method: 'GET'"));
  assert(!html.includes('DEMO_ONLY')); assert(!html.includes('/示例工作区/'));
});
pass('设置只呈现实际目录与个人要求，沿用导航、响应式与运行观测', () => {
  const app=readFileSync('src/settings/SettingsApp.tsx','utf8'), sections=readFileSync('src/settings/ConfigSections.tsx','utf8');
  assert(app.includes('RunMonitor')); assert(app.includes('ConfigPage'));
  for(const label of ['文件位置','个人要求','内部运行位置','组件分工']) assert(sections.includes(label));
  assert(sections.includes("['destination', 'materials', 'config']"));
  assert(!sections.includes('article-preview'));
  assert(unified.includes('@media (max-width: 760px)')); assert(unified.includes('env(safe-area-inset-bottom)'));
  assert(readFileSync('src/settings/real-settings.css','utf8').includes('overflow-wrap: anywhere'));
});
function tokens(block) { return Object.fromEntries([...block.matchAll(/--([a-z0-9-]+):\s*([^;]+);/g)].map(m => [m[1], m[2].trim()])); }
pass('连接图在宽窄屏保持节点边界、间距与曲线端点', () => {
  const definitions = stripTypeScriptTypes(readFileSync('src/settings/connections.ts', 'utf8')).replace(/^export /gm, '');
  const geometry = stripTypeScriptTypes(readFileSync('src/settings/flow-geometry.ts', 'utf8')).replace(/^import .*;$/gm, '').replace(/^export /gm, '');
  const sandbox = { exports: {} };
  runInNewContext(`const providerDefinitions = (() => { ${definitions}; return providers; })();\n${geometry}\nexports.layout = flowGeometry; exports.point = curvePoint; exports.path = curvePath;`, sandbox);
  for (const width of [280, 326, 354, 394, 564, 640, 700, 904, 1150, 1600]) {
    const layout = sandbox.exports.layout(width);
    assert.equal(layout.nodes.length, 13); assert.equal(layout.curves.length, 12);
    assert.equal(layout.nodes.find(node => node.id === 'content').label, '资料目录');
    assert.equal(layout.nodes.find(node => node.id === 'obsidian').label, '知识目录');
    const trunk = layout.curves.find(curve => curve.id === 'soota-lorelab');
    assert(trunk.straight); assert(sandbox.exports.path(trunk).includes(' L '));
    assert(trunk.points.every(point => width < 640 ? point.x === trunk.points[0].x : point.y === trunk.points[0].y));
    for (const node of layout.nodes) {
      assert(node.x - node.width / 2 >= 0 && node.x + node.width / 2 <= width, `${width} ${node.id} horizontal bounds`);
      assert(node.y - 28 >= 0 && node.y + 28 <= layout.height, `${width} ${node.id} vertical bounds`);
      for (const other of layout.nodes) if (node.id !== other.id) assert(Math.abs(other.x - node.x) >= (other.width + node.width) / 2 || Math.abs(other.y - node.y) >= 56, `${width} node collision ${node.id}/${other.id}`);
    }
    for (const curve of layout.curves) {
      if (curve !== trunk) assert(sandbox.exports.path(curve).includes(' C '));
      const start = sandbox.exports.point(curve, 0), end = sandbox.exports.point(curve, 1);
      assert.equal(start.x, curve.points[0].x); assert.equal(start.y, curve.points[0].y);
      assert.equal(end.x, curve.points[3].x); assert.equal(end.y, curve.points[3].y);
    }
  }
});
function resolve(palette, key, seen = new Set()) {
  assert(!seen.has(key), `Circular theme variable: ${key}`);
  seen.add(key);
  const value = palette[key];
  assert(value, `Missing theme variable: ${key}`);
  const alias = value.match(/^var\(--([a-z0-9-]+)\)$/);
  return alias ? resolve(palette, alias[1], seen) : value;
}
function luminance(hex) {
  assert(/^#[0-9a-f]{6}$/i.test(hex), `Expected opaque sRGB color: ${hex}`);
  const rgb = hex.slice(1).match(/../g).map(v => parseInt(v, 16) / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
  return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
}
const dark = tokens(themeTokens.match(/:root\[data-design="flow"\]\s*\{([\s\S]*?)\}/)[1]);
const light = tokens(themeTokens.match(/:root\[data-design="flow"\]\[data-theme="light"\]\s*\{([\s\S]*?)\}/)[1]);
const palettes = {dark, light: {...dark, ...light}};
pass('深浅两套主题的正文、辅助字、状态、主按钮与 hover 对比度 ≥ 4.5:1', () => {
  for (const [theme,p] of Object.entries(palettes)) {
    const lum = key => luminance(resolve(p, key));
    const pairs=[['fg','bg'],['fg','surface'],['muted','bg'],['muted','surface'],['muted','selected'],['fg','selected'],['text-on-accent','interactive-accent'],['accent','bg'],['accent','selected'],['hover-fg','hover'],['success','surface'],['danger','surface'],['warn','surface']];
    for (const [fg,bg] of pairs) {
      const a=lum(fg),b=lum(bg); const ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
      contrasts.push({theme,pair:`${fg}/${bg}`,ratio:Number(ratio.toFixed(2))});assert(ratio>=4.5,`${theme} ${fg}/${bg}: ${ratio}`);
    }
    const a=lum('accent-fg'), b=lum('primary-hover'), ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    const base=(Math.max(a,lum('interactive-accent'))+.05)/(Math.min(a,lum('interactive-accent'))+.05);
    assert(ratio>=base,`${theme} hover lowers contrast`);
    contrasts.push({theme,pair:'accent-fg/primary-hover',ratio:Number(ratio.toFixed(2))});
    const c=lum('control-border'),d=lum('surface'),br=(Math.max(c,d)+.05)/(Math.min(c,d)+.05); assert(br>=3,`${theme} control border ${br}`);
    contrasts.push({theme,pair:'control-border/surface',ratio:Number(br.toFixed(2))});
  }
});
mkdirSync('output', {recursive:true});
writeFileSync('output/static-verification.json', JSON.stringify({scope:'LoreLab 配置台', status:'passed', checks, contrasts}, null, 2));
