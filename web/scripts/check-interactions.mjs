import { JSDOM, VirtualConsole } from 'jsdom';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import assert from 'node:assert/strict';
import { within, waitFor } from '@testing-library/dom';
import userEvent from '@testing-library/user-event';

// Execute the actual production bundle. JSDOM does not measure visual layout.
const report = { scope: 'LoreLab 配置台交互回归', environment: 'JSDOM / production standalone bundle', browserVisualCheck: 'JSDOM 不验证视觉；响应式与像素布局需要实际浏览器检查', checks: [], errors: [], network: [] };
const virtualConsole = new VirtualConsole();
virtualConsole.on('jsdomError', error => { if (!error.message.includes('Could not parse CSS stylesheet')) report.errors.push(error.message); });
const html = readFileSync('dist/lorelab-settings.html', 'utf8');
const motionMedia = [], intersections = [], resizeObservers = [];
let particleDraws = 0;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
let monitorComplete = false, monitorOnline = true, monitorEmpty = false;
const firstRun = 'a'.repeat(24), secondRun = 'b'.repeat(24);
function monitorFixture(id = firstRun) {
  const complete = id === secondRun || monitorComplete;
  const status = complete ? 'complete' : 'failed', statusLabel = complete ? '已完成' : '失败';
  return { id, name: id === firstRun ? '采集任务 A' : '采集任务 B', recordId: id, kind: 'soota', status, statusLabel,
    rawStatus: complete ? 'completed' : 'failed', updatedAt: '2026-11-04T00:00:00Z', itemCount: 1,
    steps: [{ id: 'inputs', name: '展开来源', status: 'complete', statusLabel: '已完成', counts: [{ label: '已完成', count: 1 }], providers: [], artifacts: [], artifactCount: 0 },
      { id: 'content', name: '采集原文', status, statusLabel, counts: [{ label: statusLabel, count: 1 }], providers: ['http'], artifacts: complete ? ['context.md'] : [], artifactCount: complete ? 1 : 0 }],
    connections: [{ from: 'inputs', to: 'content' }],
    events: [{ id: 'inputs', step: 'inputs', message: '来源展开：已完成', detail: '', status: 'complete' },
      { id: 'content', step: 'content', message: complete ? '原文采集完成' : '正文请求超时', detail: '项目：one\n执行器：http', status }],
    eventCount: 2, recordPath: '/test-only/jobs/one.json', historyAvailable: false };
}
let settingsOnline=true, rejectSave=false, settingsRevision=1;
const settingsWrites=[];
const field=(key,label,group,page,kind,value,locked='')=>({key,label,group,page,kind,value,locked,options:[],note:'',source:'/test-only/config.json'});
let savedSettings={version:1,revision:'1',token:'local-session',workspaceReady:true,
 fields:[field('workspace','个人工作目录','文章与个人文件','storage','path','/test-only/personal'),
 field('subdir','文章子目录','文章与个人文件','storage','text','knowledge'),field('profile','个人提炼要求','个人规则','storage','multiline','# Preferences'),
 field('delete_verified','已有清理设置','原帖保护','storage','boolean',true,'在具体任务中设置'),field('soota.default_language','默认语言','采集偏好','capture','text','zh'),
 {...field('soota.routing.disabled_providers','停用的来源','来源选择','capture','list',[]),options:['yt-dlp','opencli','opencli-mcp','tikhub','monid','treg','weir']},
 field('soota.monid.enabled','启用','Monid','services','boolean',false),field('soota.monid.base_url','服务地址','Monid','services','text','https://test-only.invalid/monid'),
 field('soota.treg.enabled','启用','Treg','services','boolean',false),field('soota.weir.enabled','启用','Weir','services','boolean',true),
 field('soota.opencli_mcp.enabled','启用','OpenCLI MCP','services','boolean',false),
 field('soota.monid.timeout_seconds','请求超时（秒）','Monid','services','number',75),
 field('soota.opencli.binary','命令位置','OpenCLI','services','text','/test-only/opencli'),
 field('soota.routing.priorities','按平台与内容设置顺序','来源选择','capture','json',{youtube:['yt-dlp']}),
 field('soota.asr.model','转写模型','音频与转写','capture','text','existing-model'),
 field('runbook','操作手册（可选）','文章与个人文件','storage','path','/test-only/runbook.md'),
 field('future.technical','未来内部参数','新内部设置','storage','text','keep-in-file'),
 {...field('soota.payment.mode','付费确认方式','费用确认','capture','select','ask'),options:['ask','auto']}],
 locations:[{key:'workspace',label:'个人工作目录',path:'/test-only/personal',purpose:'普通个人文件夹。',exists:true,directory:true},{key:'destination',label:'文章保存位置',path:'/test-only/personal/knowledge',purpose:'完成的文章。',exists:true,directory:true},
 {key:'soota-cache',label:'采集缓存',path:'/test-only/internal-cache',purpose:'内部缓存。',exists:true,directory:true}],
 tools:['LoreLab','Soota','Cubox CLI','幕布 CLI'].map(name=>({name,purpose:'测试入口',available:true,path:'/test-only/cli'}))};
const response=(value,status=200)=>({ok:status===200,status,headers:{get:()=> 'application/json'},json:async()=>structuredClone(value)});
const options = {
  url: 'http://127.0.0.1:43177/?page=storage', runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole,
  beforeParse(w) {
    w.matchMedia = query => {
      const listeners = new Set();
      const media = { matches: false, media: query, addListener() {}, removeListener() {}, addEventListener(_type, fn) { listeners.add(fn); }, removeEventListener(_type, fn) { listeners.delete(fn); }, dispatchEvent() { listeners.forEach(fn => fn({ matches: media.matches })); return true; } };
      if (query.includes('prefers-reduced-motion')) motionMedia.push(media);
      return media;
    };
    w.ResizeObserver = class { constructor(callback) { this.callback = callback; this.active = true; resizeObservers.push(this); } observe(target) { this.target = target; } unobserve() {} disconnect() { this.active = false; } };
    w.IntersectionObserver = class { constructor(callback) { this.callback = callback; this.active = true; intersections.push(this); } observe() {} disconnect() { this.active = false; } };
    // Canvas drawing is instrumented, not rasterized. No JSDOM canvas warning is suppressed.
    w.HTMLCanvasElement.prototype.getContext = () => ({ setTransform() {}, clearRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {}, arc() { particleDraws++; }, fill() {} });
    Object.defineProperty(w, 'devicePixelRatio', { configurable: true, value: 3 });
    w.HTMLElement.prototype.scrollTo = function (o) { this.scrollTop = o.top || 0; };
    w.HTMLElement.prototype.scrollIntoView = () => {}; // Base UI internal focus helper, no layout claim.
    w.fetch = async (path, request) => {
      report.network.push(`${request?.method} ${path}`);
      if(path.startsWith('/api/settings')) {
        if(!settingsOnline) throw new Error('本机配置服务不可用');
        if(request.method==='GET') return response(savedSettings);
        assert.equal(request.headers['X-LoreLab-Token'],'local-session'); const body=JSON.parse(request.body);
        if(path==='/api/settings/check') return response({ok:true,message:'设置和目录检查通过；尚未保存。'});
        if(path==='/api/settings/open') return response({ok:true,message:'已打开所在文件夹。'});
        assert.equal(request.method,'PATCH');
        settingsWrites.push(body.changes);
        if(rejectSave) return response({error:'配置已在其他地方修改，请重新读取。'},409);
        savedSettings={...savedSettings,revision:String(++settingsRevision),fields:savedSettings.fields.map(f=>Object.hasOwn(body.changes,f.key)?{...f,value:body.changes[f.key]}:f)};
        return response(savedSettings);
      }
      assert.equal(request?.method, 'GET');
      assert(['/api/runs', `/api/runs/${firstRun}`, `/api/runs/${secondRun}`].includes(path));
      if (!monitorOnline) throw new Error('观测服务不可用');
      const value = path === '/api/runs' ? { readOnly: true, unreadable: 0, runs: monitorEmpty ? [] : [monitorFixture(), monitorFixture(secondRun)] }
        : monitorFixture(path.split('/').at(-1));
      return { ok: true, headers: { get: () => 'application/json' }, json: async () => value };
    };
    w.XMLHttpRequest.prototype.open = (...args) => { report.network.push(String(args[1])); throw new Error('禁止网络请求'); };
    w.PointerEvent = class extends w.MouseEvent { constructor(type, init = {}) { super(type, init); this.pointerId = init.pointerId || 1; this.pointerType = init.pointerType || 'mouse'; this.isPrimary = init.isPrimary ?? true; } };
    w.HTMLElement.prototype.hasPointerCapture = () => false;
    w.HTMLElement.prototype.setPointerCapture = () => {};
    w.HTMLElement.prototype.releasePointerCapture = () => {};
  }
};
const dom = new JSDOM(html, options);
const w = dom.window;
Object.assign(globalThis, { window: w, document: w.document, HTMLElement: w.HTMLElement, Node: w.Node });
const doc = within(w.document.body);
const user = userEvent.setup({ document: w.document });
const wait = fn => waitFor(fn, { container: w.document.body, timeout: 5000 });
const button = (name, scope = doc) => scope.getByRole('button', { name, exact: true });
const click = async (name, scope = doc) => user.click(button(name, scope));
const dialog = () => within(doc.getByRole('dialog'));
const check = async (name, fn) => { await fn(); report.checks.push(name); console.log('PASS', name); };
const input = async (element, value) => { await user.clear(element); await user.type(element, value); };
const select = async (name, value) => { doc.getByRole('combobox', { name, exact: true }).focus(); await user.keyboard('{ArrowDown}'); await user.click(await doc.findByRole('option', { name: value, exact: true })); };
const close = async () => { await user.keyboard('{Escape}'); await wait(() => assert(!doc.queryByRole('dialog'))); };
const tab = async name => user.click(doc.getByRole('tab', { name, exact: true }));
const edge = id => w.document.querySelector(`[data-flow-edge="${id}"]`);
try {
  await wait(()=>assert(doc.getByText('本机真实配置')));
  await check('真实文件位置与流程分工，无示例与自动授权开关',async()=>{
    assert.equal(w.document.querySelectorAll('.category-navigation button').length,4);
    assert(doc.getByRole('heading',{name:'文件与规则',level:1})); assert(doc.getByText('/test-only/personal/knowledge'));
    const toggle=doc.getByRole('switch',{name:'已有清理设置'}); assert(toggle.hasAttribute('disabled')||toggle.getAttribute('aria-disabled')==='true');
    await click('Agent 提取与分类'); assert(doc.getByText(/分类不是 CLI 自行推断/));
  });
  const expand=async name=>{ const section=doc.getByRole('region',{name,exact:true}), detail=section.querySelector('.settings-disclosure'); if(detail&&!detail.open) await user.click(detail.querySelector('summary')); return within(section); };
  await check('目录检查与打开调用本机接口，保存经服务返回并可重新读取',async()=>{
    await click('打开个人工作目录'); await wait(()=>assert(doc.getByText('已打开所在文件夹。')));
    const section=await expand('文章与个人文件'); await input(section.getByRole('textbox',{name:'文章子目录'}),'articles');
    await click('检查设置'); await wait(()=>assert(doc.getByText('设置和目录检查通过；尚未保存。')));
    assert.equal(savedSettings.fields.find(f=>f.key==='subdir').value,'knowledge');
    await click('查看修改'); assert(dialog().getByText('articles')); await close();
    await click('保存配置'); await wait(()=>assert(button('保存配置').disabled));
    assert.equal(savedSettings.fields.find(f=>f.key==='subdir').value,'articles');
    await click('重新读取'); await wait(()=>assert.equal(section.getByRole('textbox',{name:'文章子目录'}).value,'articles'));
  });
  await check('未保存保护、主题切换保留草稿、失败保留并在刷新后继续',async()=>{
    const section=await expand('文章与个人文件'); await input(section.getByRole('textbox',{name:'文章子目录'}),'next');
    await click('切换为浅色主题'); assert.equal(section.getByRole('textbox',{name:'文章子目录'}).value,'next');
    await click('采集与费用'); assert(doc.getByRole('dialog')); await click('继续编辑',dialog());
    rejectSave=true; await click('保存配置'); await wait(()=>assert(doc.getByRole('alert').textContent.includes('其他地方修改')));
    await click('重新读取'); await wait(()=>assert(!button('重新读取').disabled)); assert.equal(section.getByRole('textbox',{name:'文章子目录'}).value,'next');
    rejectSave=false; await click('采集与费用'); await click('保存后切换',dialog());
    await wait(()=>assert(doc.getByRole('heading',{name:'采集与费用',level:1})));
  });
  await check('个人规则编辑与撤销，服务断线保留真实快照',async()=>{
    await click('文件与规则'); const section=await expand('个人规则');
    await input(section.getByRole('textbox',{name:'个人提炼要求'}),'Keep evidence.'); await click('保存配置'); await wait(()=>assert(button('保存配置').disabled));
    assert.equal(savedSettings.fields.find(f=>f.key==='profile').value,'Keep evidence.');
    await input(section.getByRole('textbox',{name:'个人提炼要求'}),'Discard'); await click('撤销'); assert.equal(section.getByRole('textbox',{name:'个人提炼要求'}).value,'Keep evidence.');
    settingsOnline=false; await click('重新读取'); await wait(()=>assert(doc.getByRole('alert'))); assert(doc.getByText('/test-only/personal/knowledge')); assert(!doc.queryByText('示例数据'));
    settingsOnline=true; await click('重新读取'); await wait(()=>assert(!doc.queryByRole('alert')));
  });
  await check('连接概览恢复：点选真实字段，草稿同步完整表单，保存与撤销反映到连线', async()=>{
    await click('连接与服务'); assert.equal(doc.getByRole('tab',{name:'连接概览'}).getAttribute('aria-selected'),'true');
    assert.equal(w.document.querySelectorAll('.flow-node').length,13);
    assert(button('选择连接 Cubox').textContent.includes('入口可用')); assert(button('选择连接 幕布').textContent.includes('入口可用'));
    assert.equal(edge('Monid-soota').dataset.active,'false'); assert.equal(edge('Weir-soota').dataset.active,'true');
    assert(!doc.queryByRole('button',{name:'测试当前连接'}));
    await click('选择连接 Monid'); assert(!w.document.querySelector('[aria-label="服务地址"]'));
    await user.click(doc.getByRole('switch',{name:'使用 Monid'})); assert.equal(edge('Monid-soota').dataset.active,'true');
    await tab('服务配置'); assert.equal(doc.getByRole('switch',{name:'使用 Monid'}).getAttribute('aria-checked'),'true');
    await click('保存配置'); await wait(()=>assert(button('保存配置').disabled));
    await tab('连接概览'); assert.equal(edge('Monid-soota').dataset.active,'true'); assert.equal(button('选择连接 Monid').getAttribute('aria-pressed'),'true');
    await click('选择连接 TikHub'); await user.click(doc.getByRole('switch',{name:'使用 TikHub'}));
    assert.equal(edge('TikHub-soota').dataset.active,'false'); assert(button('选择连接 TikHub').textContent.includes('已停用'));
    await click('撤销'); assert.equal(edge('TikHub-soota').dataset.active,'true');
    await click('选择连接 Monid'); await user.click(doc.getByRole('switch',{name:'使用 Monid'}));
    await click('Soota：打开采集与费用'); assert(doc.getByRole('dialog')); await click('继续编辑',dialog());
    assert.equal(doc.getByRole('switch',{name:'使用 Monid'}).getAttribute('aria-checked'),'false'); await click('撤销');
  });
  await check('GUI 仅保留日常设置，底层参数不渲染也不随保存改写',async()=>{
    const hiddenKeys=['soota.monid.base_url','soota.monid.timeout_seconds','soota.opencli.binary','soota.routing.priorities','soota.asr.model','runbook','future.technical'];
    const hiddenBefore=savedSettings.fields.filter(field=>hiddenKeys.includes(field.key));
    await tab('服务配置');
    for(const label of ['服务地址','请求超时（秒）','命令位置']) assert(!w.document.querySelector(`[aria-label="${label}"]`));
    await click('采集与费用');
    assert(!w.document.querySelector('[aria-label="按平台与内容设置顺序"]')); assert(!w.document.querySelector('[aria-label="转写模型"]'));
    assert(!doc.queryByRole('checkbox',{name:'monid',exact:true}));
    await select('付费确认方式','在任务预算内自动确认'); await click('保存配置'); await wait(()=>assert(button('保存配置').disabled));
    assert.deepEqual(settingsWrites.at(-1),{'soota.payment.mode':'auto'});
    assert.deepEqual(savedSettings.fields.filter(field=>hiddenKeys.includes(field.key)),hiddenBefore);
    await click('文件与规则'); assert(!w.document.querySelector('[aria-label="操作手册（可选）"]')); assert(!w.document.querySelector('[aria-label="未来内部参数"]'));
    assert(!w.document.body.textContent.includes('/test-only/internal-cache'));
    await click('连接与服务'); await tab('连接概览');
  });
  await check('来源开关协调组件开关和停用名单，保留其他来源且遵守只读字段',async()=>{
    savedSettings={...savedSettings,revision:String(++settingsRevision),fields:savedSettings.fields.map(field=>
      field.key==='soota.monid.enabled'?{...field,value:false}:field.key==='soota.routing.disabled_providers'?{...field,value:['monid','tikhub']}:field)};
    await click('重新读取'); await wait(()=>assert(!button('重新读取').disabled));
    assert.equal(doc.getByRole('switch',{name:'使用 Monid'}).getAttribute('aria-checked'),'false');
    await user.click(doc.getByRole('switch',{name:'使用 Monid'})); await click('保存配置'); await wait(()=>assert(button('保存配置').disabled));
    assert.deepEqual(settingsWrites.at(-1),{'soota.routing.disabled_providers':['tikhub'],'soota.monid.enabled':true});
    assert.equal(edge('Monid-soota').dataset.active,'true'); assert.equal(edge('TikHub-soota').dataset.active,'false');
    savedSettings.fields=savedSettings.fields.map(field=>field.key==='soota.routing.disabled_providers'?{...field,locked:'由环境变量指定'}:field);
    await click('重新读取'); await wait(()=>assert(!button('重新读取').disabled));
    const locked=doc.getByRole('switch',{name:'使用 Monid'}); assert(locked.hasAttribute('disabled')||locked.getAttribute('aria-disabled')==='true');
    savedSettings.fields=savedSettings.fields.map(field=>({...field,locked:field.key==='soota.routing.disabled_providers'?'':field.locked}));
    await click('重新读取'); await wait(()=>assert(!button('重新读取').disabled));
  });
  await check('流光在暂停、减少动效、后台和离屏时停止，缩放与离页正确释放', async()=>{
    const stage=()=>w.document.querySelector('.flow-stage');
    await wait(()=>assert(particleDraws>0)); await click('暂停流动'); assert.equal(stage().dataset.motion,'paused');
    let draws=particleDraws; await delay(70); assert.equal(particleDraws,draws);
    await click('继续流动'); await wait(()=>assert.equal(stage().dataset.motion,'running'));
    const media=motionMedia.at(-1); media.matches=true; media.dispatchEvent(); await wait(()=>assert.equal(stage().dataset.motion,'reduced'));
    draws=particleDraws; await delay(70); assert.equal(particleDraws,draws);
    media.matches=false; media.dispatchEvent(); await wait(()=>assert.equal(stage().dataset.motion,'running'));
    Object.defineProperty(w.document,'hidden',{configurable:true,value:true}); w.document.dispatchEvent(new w.Event('visibilitychange'));
    await wait(()=>assert.equal(stage().dataset.motion,'paused'));
    Object.defineProperty(w.document,'hidden',{configurable:true,value:false}); w.document.dispatchEvent(new w.Event('visibilitychange'));
    const observer=intersections.at(-1); observer.callback([{isIntersecting:false}]); await wait(()=>assert.equal(stage().dataset.motion,'paused'));
    observer.callback([{isIntersecting:true}]); await wait(()=>assert.equal(stage().dataset.motion,'running'));
    const resize=resizeObservers.findLast(item=>item.active&&item.target===stage());
    stage().getBoundingClientRect=()=>({width:354}); resize.callback();
    await wait(()=>assert.equal(w.document.querySelector('.flow-particles').width,708)); assert.equal(stage().dataset.compact,'true');
    await tab('服务配置'); assert(!w.document.querySelector('.flow-stage')); assert(!observer.active); assert(!resize.active);
    draws=particleDraws; await delay(70); assert.equal(particleDraws,draws);
  });
  await check('折叠导航与只读运行入口，不再包含模拟执行操作', async()=>{
    await click('收起侧栏');
    assert.equal(w.document.querySelector('.workbench-sidebar').dataset.collapsed,'true');
    button('运行记录').focus(); await user.keyboard('{Enter}');
    await wait(()=>assert(doc.getByRole('combobox',{name:'选择任务'})));
    assert(doc.getByText('只读记录'));
    for(const name of ['运行示例','暂停','继续','重试采集','审阅分析','重新运行']) assert(!doc.queryByRole('button',{name,exact:true}));
    assert(!w.document.querySelector('.save-bar')); assert(!w.document.querySelector('.run-details'));
    await click('展开侧栏');
  });
  await check('真实记录契约的节点、错误与筛选联动，详情可收起并回焦', async()=>{
    assert(w.document.querySelector('[data-run-from="inputs"][data-run-to="content"]'));
    assert(!w.document.querySelector('.run-node-output'));
    await click('查看记录：正文请求超时');
    assert.equal(button('采集原文，失败').getAttribute('aria-pressed'),'true');
    assert(w.document.querySelector('.run-event-detail').textContent.includes('项目：one'));
    await click('展开来源，已完成'); assert(!w.document.querySelector('.run-event-detail'));
    assert(w.document.querySelector('.run-details'));
    await click('收起节点详情'); assert.equal(w.document.activeElement,button('展开来源，已完成'));
    await user.click(doc.getByRole('switch',{name:'仅看所选步骤'}));
    assert.equal(w.document.querySelectorAll('.run-event').length,1);
    await user.click(doc.getByRole('switch',{name:'仅看所选步骤'}));
  });
  await check('刷新同步脚本新状态，保留手动选中节点，任务选择可切换', async()=>{
    monitorComplete=true; await click('刷新');
    await wait(()=>assert(button('采集原文，已完成')));
    assert.equal(w.document.querySelector('.run-node-output').textContent,'context.md');
    assert.equal(button('展开来源，已完成').getAttribute('aria-pressed'),'true');
    await select('选择任务','采集任务 B');
    await wait(()=>assert.equal(doc.getByRole('combobox',{name:'选择任务'}).textContent.trim(),'采集任务 B'));
    await select('选择任务','采集任务 A');
    await wait(()=>assert(button('采集原文，已完成')));
  });
  await check('断线明确显示旧记录，恢复后可显示真实空态', async()=>{
    monitorOnline=false; await click('刷新');
    await wait(()=>assert(doc.getByRole('alert').textContent.includes('当前保留上次读取的记录')));
    assert(button('采集原文，已完成'));
    monitorOnline=true; monitorEmpty=true; await click('刷新');
    await wait(()=>assert(doc.getByText('还没有运行记录')));
    assert(!w.document.querySelector('.run-pipeline')); assert(!doc.queryByRole('alert'));
    monitorEmpty=false; await click('刷新'); await wait(()=>assert(button('采集原文，已完成')));
  });
  await check('离页停止轮询，返回保留选择，全部请求仅为本机 GET', async()=>{
    await select('选择任务','采集任务 B'); await click('采集与费用');
    const count=report.network.length; await delay(2100); assert.equal(report.network.length,count);
    await click('运行记录'); await wait(()=>assert(doc.getByRole('combobox',{name:'选择任务'})));
    assert.equal(doc.getByRole('combobox',{name:'选择任务'}).textContent.trim(),'采集任务 B');
    assert(report.network.filter(path=>path.includes('/api/runs')).every(path=>path.startsWith('GET /api/runs')));
    assert.equal(report.errors.length,0,report.errors.join('\n'));
  });
  report.status='passed';
} catch(error) { report.status='failed'; report.failure=error.message.slice(0,3500); console.error('FAIL',error.message.slice(0,3500)); process.exitCode=1; }
finally { mkdirSync('output',{recursive:true}); writeFileSync('output/verification.json',JSON.stringify(report,null,2)); dom.window.close(); }
