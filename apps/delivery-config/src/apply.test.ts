import {test,expect} from 'bun:test';
import {readFileSync} from 'fs';
import {Window} from 'happy-dom';
import {Draft,cell,type Config,type Evidence} from './draft';
const a={agent:'pi',model:'alpha',effort:'high'},b={agent:'claude',model:'beta',effort:'low'};
const names=['planning','design','frontend','backend','testing'];
function setup(){
 const config:Config={work:Object.fromEntries(names.map(n=>[n,{...(n==='planning'?a:b),fallbacks:[{...b}],candidates:[{...b}]}])),review:{implementation:{standards:{...b,candidates:[a]}}},modes:{keep:true},model_families:{pi:{alpha:{family:'alpha',source:'user_declared'}}}};
 config.work.research={...b};config.work.planning!.fallbacks=[a];
 const d=new Draft(config);
 const evidence:Evidence={request_id:'1',observed_at:'now',gateway:{status:'ok'},sources:{pi:{status:'ok',next_step:''}},capabilities:{pi:{binary:true,models:{alpha:['high']}}}};
 d.beginProbe('1');d.acceptProbe(evidence);return d;
}
const targets=['work.design','work.frontend','work.backend','work.testing','work.research'];
test('R1 只复制选中主模型三项，整行覆盖会破坏备用',()=>{
 const d=setup(),expected=structuredClone(d.config);
 for(const p of targets)Object.assign(cell(expected,p),a);
 expect(d.applyPrimary('work.planning',[...targets,'work.planning','review.implementation.standards','work.nonexistent','work.design','work.design.fallbacks.0'])).toEqual({kind:'applied',changed:targets});
 expect(d.config).toEqual(expected);
});
test('R2 未核对与来源不可用均拒绝，拒绝前后一字不改',()=>{
 for(const kind of ['idle','checking','unreachable','tool_off','model_gone','effort_gone','incomplete','no_target']){
 const d=setup();
 if(kind==='idle')d.check={kind:'idle'};
 if(kind==='checking')d.beginProbe('2');
 if(kind==='unreachable')d.check={kind:'unreachable',cause:'gateway'};
 if(kind==='tool_off')d.evidence!.sources.pi!.status='off';
 if(kind==='model_gone')d.config.work.planning!.model='gone';
 if(kind==='effort_gone')d.config.work.planning!.effort='ultra';
 if(kind==='incomplete')d.config.work.planning!.effort='';
 const before=JSON.stringify(d.config);
 const result=d.applyPrimary('work.planning',kind==='no_target'?['work.planning','work.nonexistent','review.implementation.standards']:targets);
 const reason=['idle','checking','unreachable'].includes(kind)?{kind:'not_checked'}:kind==='no_target'?{kind:'no_target'}:{kind:'source',status:kind==='tool_off'?{kind,reason:'没有该工具的核对结果'}:{kind}};
 expect(result).toEqual({kind:'refused',reason});expect(JSON.stringify(d.config)).toBe(before);
 }
});
test('R4 按页面顺序列所有其他工作项，已相同不计数',()=>{
 const d=setup();Object.assign(d.config.work.design!,a);
 expect(d.applyTargets('work.planning')).toEqual([{path:'work.design',same:true},{path:'work.frontend',same:false},{path:'work.backend',same:false},{path:'work.testing',same:false},{path:'work.research',same:false}]);
 expect(d.applyPrimary('work.planning',targets)).toEqual({kind:'applied',changed:targets.slice(1)});
 expect(d.applyPrimary('work.planning',targets)).toEqual({kind:'applied',changed:[]});
});
test('复制遵守选择闸门，已核对但选择被禁用也不能写草稿',()=>{
 const d=setup();d.canEdit=()=>({select:false,addToQueue:false});const before=structuredClone(d.config);
 expect(d.canEdit().select).toBe(false);
 expect(d.applyPrimary('work.planning',targets)).toEqual({kind:'refused',reason:{kind:'not_checked'}});
 expect(d.config).toEqual(before);
});

test('.group-bind-select 使用已定义的 --ink 色板，不使用未定义的 --fg',()=>{
 const css=readFileSync(new URL('./style.css',import.meta.url),'utf8');
 const win=new Window();
 const sheet=new win.CSSStyleSheet();
 sheet.replaceSync(css);
 const rules=[...sheet.cssRules].filter((r):r is CSSStyleRule=>r.type===1);
 const bindRule=rules.find(r=>r.selectorText==='.group-bind-select');
 expect(bindRule).toBeDefined();
 expect(bindRule!.style.getPropertyValue('color')).toBe('var(--ink)');
 expect(css).not.toContain('var(--fg)');
});

test('#close-diagnostic、#recover 与 #cancel-apply 使用 .plain 按钮样式，且 .apply-popup 支持 Tab/Shift+Tab 焦点循环与 Escape 恢复焦点',async()=>{
 const win=new Window({width:1200,height:800});
 const doc=win.document;
 const cfg:Config={
  version:7,
  model_families:{},
  work:Object.fromEntries(['planning','design','frontend','backend'].map((n,i)=>[n,{...(i===0?a:b),fallbacks:[]}])),
  review:Object.fromEntries(['implementation','whole-change'].map(s=>[s,Object.fromEntries(['standards','spec'].map(x=>[x,{...a,candidates:[]}]))])),
  modes:{},
 };
 const prev={window:(globalThis as Record<string,unknown>).window,document:(globalThis as Record<string,unknown>).document,navigator:(globalThis as Record<string,unknown>).navigator,mygo:(globalThis as Record<string,unknown>).mygo};
 Object.assign(globalThis,{
  window:win,
  document:doc,
  navigator:win.navigator,
  mygo:{
   call:async(name:string,id:string)=>{
    if(name==='Host.ReadBoard')return {schema:1,generated_at:'2026-01-01T00:00:00Z',lanes_root:'/tmp',repos:[],inbox:[],probes:[],errors:[]};
    if(name==='Host.AppInfo')return {config_path:'/tmp/apply-test.json'};
    if(name==='Host.ReadConfig')return {file_state:'ready',config:structuredClone(cfg),base_hash:'h1',cells:{}};
    if(name==='Host.ProbeCapabilities')return {request_id:id,observed_at:'now',gateway:{status:'ok'},sources:{pi:{status:'ok'},claude:{status:'ok'}},capabilities:{pi:{binary:true,models:{alpha:['high']}},claude:{binary:true,models:{beta:['low']}}}};
    if(name==='Host.Apply')return {status:'rejected',error:{code:'base_conflict'}};
    throw Error(name);
   },
  },
 });
 try {
  doc.body.innerHTML='<div id="app"></div>';
  await import('./main?apply-a11y');
  await new Promise(r=>setTimeout(r,30));

  // 打开诊断页：#close-diagnostic 具备 .plain 类
  doc.querySelector<HTMLButtonElement>('#diagnostic')!.click();
  const closeDiag=doc.querySelector<HTMLButtonElement>('#close-diagnostic')!;
  expect(closeDiag).not.toBeNull();
  expect(closeDiag.classList.contains('plain')).toBe(true);
  closeDiag.click();

  // 打开批量复制弹层：#cancel-apply 具备 .plain 类，Tab / Shift+Tab 在弹层内循环焦点，Escape 关闭并恢复焦点
  const trigger=()=>doc.querySelector<HTMLButtonElement>('button[data-apply-from="work.planning"]')!;
  trigger().click();
  const popup=doc.querySelector<HTMLElement>('.apply-popup')!;
  expect(popup).not.toBeNull();
  const cancelBtn=popup.querySelector<HTMLButtonElement>('#cancel-apply')!;
  const applyBtn=popup.querySelector<HTMLButtonElement>('#apply-primary')!;
  expect(cancelBtn.classList.contains('plain')).toBe(true);

  const checkboxes=[...popup.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')];
  expect(checkboxes.length).toBe(3);
  expect(doc.activeElement===checkboxes[0]).toBe(true);

  const sendKey=(key:string,shiftKey=false)=>{
   (doc.activeElement as HTMLElement).dispatchEvent(new win.KeyboardEvent('keydown',{key,shiftKey,bubbles:true,cancelable:true}));
  };

  // Tab 正向遍历：checkbox[0] -> checkbox[1] -> checkbox[2] -> #cancel-apply -> #apply-primary -> 回绕 checkbox[0]
  sendKey('Tab');expect(doc.activeElement===checkboxes[1]).toBe(true);
  sendKey('Tab');expect(doc.activeElement===checkboxes[2]).toBe(true);
  sendKey('Tab');expect(doc.activeElement===cancelBtn).toBe(true);
  sendKey('Tab');expect(doc.activeElement===applyBtn).toBe(true);
  sendKey('Tab');expect(doc.activeElement===checkboxes[0]).toBe(true);
  expect(doc.querySelector('.apply-popup')).not.toBeNull();

  // Shift+Tab 反向回绕：checkbox[0] -> #apply-primary -> #cancel-apply
  sendKey('Tab',true);expect(doc.activeElement===applyBtn).toBe(true);
  sendKey('Tab',true);expect(doc.activeElement===cancelBtn).toBe(true);

  // Escape 关闭弹层并恢复焦点到触发按钮
  sendKey('Escape');
  expect(doc.querySelector('.apply-popup')).toBeNull();
  expect(doc.activeElement===trigger()).toBe(true);

  // 触发冲突保存：#recover 具备 .plain 类
  trigger().click();
  doc.querySelector<HTMLButtonElement>('#apply-primary')!.click();
  doc.querySelector<HTMLButtonElement>('#diff')!.click();
  doc.querySelector<HTMLButtonElement>('#save')!.click();
  await new Promise(r=>setTimeout(r,30));
  const recoverBtn=doc.querySelector<HTMLButtonElement>('#recover')!;
  expect(recoverBtn).not.toBeNull();
  expect(recoverBtn.classList.contains('plain')).toBe(true);
 } finally {
  Object.assign(globalThis,prev);
 }
});
