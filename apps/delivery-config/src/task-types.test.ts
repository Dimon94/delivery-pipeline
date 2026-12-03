import {test,expect} from 'bun:test';
import {Window} from 'happy-dom';
import {Draft, type Config} from './draft';

function makeV10Config():Config {
 const a={agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high'};
 return {
  version:10,
  dispatch:{parallel:4,max_turns:100},
  model_families:{},
  work:{
   planning:{...a,fallbacks:[],label:'规划',hint:'拆需求、定方案'},
   design:{...a,fallbacks:[],label:'设计',hint:'界面与交互'},
   frontend:{...a,fallbacks:[],label:'前端开发',hint:'写页面代码'},
   backend:{...a,fallbacks:[],label:'后端开发',hint:'写服务端代码'},
   testing:{...a,fallbacks:[],label:'测试',hint:'写测试并验证'},
  },
  review:{
   implementation:{standards:{...a,candidates:[]},spec:{...a,candidates:[]}},
   'whole-change':{standards:{...a,candidates:[]},spec:{...a,candidates:[]}},
  },
  modes:{fast:{kind:'direct',agents:{pi:{starting:{model:a.model,effort:'low'},execution:{model:a.model,effort:'low'},direct:{model:a.model,effort:'low'}}}}},
 };
}

test('设置页 UI：新增纯文本任务类型、自由删除至仅剩一项、校验拒绝、其他设置只展示 modes', async()=>{
 const win=new Window(),doc=win.document;
 const initial=makeV10Config();
 let savedCandidate:Config|undefined;
 const call=async(name:string,...args:unknown[])=>{
  if(name==='Host.AppInfo')return {config_path:'/tmp/dd686-ui.json',config_kind:'test'};
  if(name==='Host.ReadConfig')return {file_state:'ready',config:structuredClone(initial),base_hash:'h1',cells:{}};
  if(name==='Host.ProbeCapabilities')return {
   request_id:args[0],
   observed_at:'now',
   gateway:{status:'ok'},
   sources:{pi:{status:'ok',next_step:''}},
   capabilities:{pi:{binary:true,models:{'magpie/auto/gpt-6.1-sol':['low','high']}}},
  };
  if(name==='Host.Apply'){
   savedCandidate=structuredClone(args[0] as Config);
   return {status:'applied',config:savedCandidate,base_hash:'h2',changed:true};
  }
  throw Error(name);
 };
 Object.assign(globalThis,{window:win,document:doc,navigator:win.navigator,mygo:{call}});
 doc.body.innerHTML='<div id="app"></div>';
 try {
  await import('./main?dd686-ui');
  await new Promise(r=>setTimeout(r,30));
  const click=(sel:string)=>{const el=doc.querySelector<HTMLButtonElement>(sel);expect(el).not.toBeNull();el!.click();};
  const setVal=(sel:string,val:string,ev:'input'|'change'='input')=>{
   const el=doc.querySelector<HTMLInputElement|HTMLSelectElement>(sel)!;
   el.value=val;
   el.dispatchEvent(new win.Event(ev,{bubbles:true}));
  };

  // 其他设置只展示 modes 摘要
  expect(doc.querySelector('.readonly-grid')).toBeNull();
  expect(doc.querySelector('.read-only')!.textContent).toContain('fast');

  // S4：新增弹层无用途下拉框，拒绝非法 id、保留词、重复 id、空 label
  click('#add-task-type');
  expect(doc.querySelector('[data-task-field="purpose"]')).toBeNull();
  setVal('[data-task-field="id"]','Bad Id');setVal('[data-task-field="label"]','测试');click('#submit-task-dialog');
  expect(doc.querySelector('.task-dialog-error')!.textContent).toContain('小写字母');
  setVal('[data-task-field="id"]','review');click('#submit-task-dialog');
  expect(doc.querySelector('.task-dialog-error')!.textContent).toContain('保留词');
  setVal('[data-task-field="id"]','planning');click('#submit-task-dialog');
  expect(doc.querySelector('.task-dialog-error')!.textContent).toContain('已存在');
  setVal('[data-task-field="id"]','advisory-doc');setVal('[data-task-field="label"]','   ');click('#submit-task-dialog');
  expect(doc.querySelector('.task-dialog-error')!.textContent).toContain('显示名称');
  expect(doc.querySelectorAll('[data-task-row]').length).toBe(5);

  // S2：合法新增 advisory-doc，无用途徽标，差异面板列出新增项，保存为 v10 且 modes 不变
  setVal('[data-task-field="id"]','advisory-doc');
  setVal('[data-task-field="label"]','咨询建议');
  setVal('[data-task-field="hint"]','提供架构与方案建议');
  setVal('[data-task-field="agent"]','pi','change');
  setVal('[data-task-field="model"]','magpie/auto/gpt-6.1-sol','change');
  setVal('[data-task-field="effort"]','high','change');
  click('#submit-task-dialog');
  expect(doc.querySelector('.task-dialog')).toBeNull();
  const row=doc.querySelector('[data-task-row="advisory-doc"]')!;
  expect(row).not.toBeNull();
  expect(row.querySelector('.purpose-badge')).toBeNull();
  click('#diff');
  expect(doc.querySelector('.diff-panel')!.textContent).toContain('咨询建议');
  expect(doc.querySelector('.diff-panel')!.textContent).toContain('已新增');
  expect(doc.querySelector<HTMLButtonElement>('#save')!.disabled).toBe(false);
  click('#save');
  await new Promise(r=>setTimeout(r,30));
  expect(savedCandidate!.version).toBe(11);
  expect(savedCandidate!.work['advisory-doc']).toEqual({
   agent:'pi',
   model:'magpie/auto/gpt-6.1-sol',
   effort:'high',
   fallbacks:[],
   label:'咨询建议',
   hint:'提供架构与方案建议',
  });
  expect(savedCandidate!.modes).toEqual(initial.modes);

  // S3：可自由删除默认任务类型，直到仅剩最后 1 个时删除按钮禁用并提示
  for(const id of ['frontend','design','planning','testing','backend']){
   click(`[data-remove-task="${id}"]`);
  }
  expect(doc.querySelectorAll('[data-task-row]').length).toBe(1);
  const lastRm=doc.querySelector<HTMLButtonElement>('[data-remove-task="advisory-doc"]')!;
  expect(lastRm.disabled).toBe(true);
  expect(lastRm.title).toBe('至少需保留一个任务类型');
  click('#diff');
  expect(doc.querySelector('.diff-panel')!.textContent).toContain('已删除');
  expect(doc.querySelector<HTMLButtonElement>('#save')!.disabled).toBe(false);
 } finally {
  await win.happyDOM.close();
 }
});

test('v8/v9 升级候选补齐 label/hint 并移除 purpose',()=>{
 const v8:Config={
  version:8,
  model_families:{},
  dispatch:{parallel:4,max_turns:100},
  work:{
   ...Object.fromEntries(['planning','design','frontend','backend','testing'].map(n=>[n,{agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high',fallbacks:[]}])),
   research:{agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high'},
   coordinator:{agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high'},
  },
  review:Object.fromEntries(['implementation','whole-change'].map(s=>[s,Object.fromEntries(['standards','spec'].map(a=>[a,{agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high',candidates:[]}]))])),
  modes:{},
 };
 const d=new Draft(v8);
 d.setBudget('parallel',2);
 expect(d.changes()).toEqual(['dispatch.parallel']);
 const cand=d.candidate();
 expect(cand.version).toBe(11);
 expect('purpose' in cand.work.research!).toBe(false);
 expect(cand.work.research?.hint).toBe('独立调查与搜索');
 expect('purpose' in cand.work.coordinator!).toBe(false);
 expect(cand.work.coordinator?.hint).toBe('当前协调会话的推荐观测值');
});
