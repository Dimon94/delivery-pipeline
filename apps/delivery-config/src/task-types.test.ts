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

test('task-dialog 与 group-dialog 原生 dialog 语义、切换下拉保焦、Esc/取消回焦与后台 probe 保护', async()=>{
 const win=new Window(),doc=win.document;
 const initial=makeV10Config();
 let holdProbe=false;
 let pendingProbe:((v:unknown)=>void)|undefined;
 let pendingId='';
 const call=async(name:string,...args:unknown[])=>{
  if(name==='Host.AppInfo')return {config_path:'/tmp/dd686-a11y.json',config_kind:'test'};
  if(name==='Host.ReadConfig')return {file_state:'ready',config:structuredClone(initial),base_hash:'h1',cells:{}};
  if(name==='Host.ProbeCapabilities'){
   if(holdProbe)return new Promise(resolve=>{pendingProbe=resolve;pendingId=String(args[0]);});
   return {
    request_id:args[0],
    observed_at:'now',
    gateway:{status:'ok'},
    sources:{pi:{status:'ok',next_step:''}},
    capabilities:{pi:{binary:true,models:{'magpie/auto/gpt-6.1-sol':['low','high'],'magpie/auto/claude-opus-5-5':['medium','high']}}},
   };
  }
  throw Error(name);
 };
 Object.assign(globalThis,{window:win,document:doc,navigator:win.navigator,mygo:{call}});
 doc.body.innerHTML='<div id="app"></div>';
 try {
  await import('./main?dialog-a11y');
  await new Promise(r=>setTimeout(r,30));
  const click=(sel:string)=>{const el=doc.querySelector<HTMLButtonElement>(sel);expect(el).not.toBeNull();el!.click();};
  const settingsView=()=>doc.querySelector<HTMLElement>('#settings-view')!;

  // 1. task-dialog (add): 原生 dialog、aria-modal、aria-labelledby、初始焦点、agent/model 变更保焦、Esc 回焦
  const addTaskBtn=()=>doc.querySelector<HTMLButtonElement>('#add-task-type')!;
  addTaskBtn().focus();
  addTaskBtn().click();
  const taskDlg=doc.querySelector<HTMLDialogElement>('dialog.task-dialog')!;
  expect(taskDlg).not.toBeNull();
  expect(taskDlg.tagName).toBe('DIALOG');
  expect(taskDlg.hasAttribute('open')).toBe(true);
  expect(taskDlg.getAttribute('aria-modal')).toBe('true');
  expect(doc.getElementById(taskDlg.getAttribute('aria-labelledby')!)?.textContent).toBe('新增任务类型');
  expect(settingsView().contains(taskDlg)).toBe(false);
  expect(settingsView().hasAttribute('inert')).toBe(true);
  expect(doc.activeElement===taskDlg.querySelector('[data-task-field="id"]')).toBe(true);

  const taskAgent=taskDlg.querySelector<HTMLSelectElement>('[data-task-field="agent"]')!;
  taskAgent.focus();
  taskAgent.value='pi';
  taskAgent.dispatchEvent(new win.Event('change',{bubbles:true}));
  expect(doc.activeElement===taskDlg.querySelector('[data-task-field="agent"]')).toBe(true);

  const taskModel=taskDlg.querySelector<HTMLSelectElement>('[data-task-field="model"]')!;
  taskModel.focus();
  taskModel.value='magpie/auto/gpt-6.1-sol';
  taskModel.dispatchEvent(new win.Event('change',{bubbles:true}));
  expect(doc.activeElement===taskDlg.querySelector('[data-task-field="model"]')).toBe(true);

  // 后台 probe 完成不销毁已打开的 dialog 且不丢失焦点
  const labelInput=taskDlg.querySelector<HTMLInputElement>('[data-task-field="label"]')!;
  labelInput.focus();
  holdProbe=true;
  doc.querySelector<HTMLButtonElement>('#refresh')!.click();
  pendingProbe!({
   request_id:pendingId,
   observed_at:'now',
   gateway:{status:'ok'},
   sources:{pi:{status:'ok',next_step:''}},
   capabilities:{pi:{binary:true,models:{'magpie/auto/gpt-6.1-sol':['low','high'],'magpie/auto/claude-opus-5-5':['medium','high']}}},
  });
  await new Promise(r=>setTimeout(r,20));
  holdProbe=false;
  expect(doc.querySelector('dialog.task-dialog')===taskDlg).toBe(true);
  expect(doc.activeElement===taskDlg.querySelector('[data-task-field="label"]')).toBe(true);

  taskDlg.dispatchEvent(new win.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
  expect(doc.querySelector('dialog.task-dialog')).toBeNull();
  expect(settingsView().hasAttribute('inert')).toBe(false);
  expect(doc.activeElement===addTaskBtn()).toBe(true);

  // 2. task-dialog (edit): 跳过 disabled id 聚焦 label，点取消回到编辑按钮
  const editPlanning=()=>doc.querySelector<HTMLButtonElement>('button[data-edit-task="planning"]')!;
  editPlanning().focus();
  editPlanning().click();
  const editDlg=doc.querySelector<HTMLDialogElement>('dialog.task-dialog')!;
  expect(doc.activeElement===editDlg.querySelector('[data-task-field="label"]')).toBe(true);
  click('#cancel-task-dialog');
  expect(doc.querySelector('dialog.task-dialog')).toBeNull();
  expect(doc.activeElement===editPlanning()).toBe(true);

  // 3. group-dialog (add & edit): 原生 dialog、agent/model 切换保焦、cancel 事件回焦
  const addGroupBtn=()=>doc.querySelector<HTMLButtonElement>('#add-group')!;
  addGroupBtn().focus();
  addGroupBtn().click();
  const groupDlg=doc.querySelector<HTMLDialogElement>('dialog.task-dialog')!;
  expect(groupDlg.tagName).toBe('DIALOG');
  expect(groupDlg.getAttribute('aria-modal')).toBe('true');
  expect(doc.getElementById(groupDlg.getAttribute('aria-labelledby')!)?.textContent).toBe('新增模型组');
  expect(doc.activeElement===groupDlg.querySelector('[data-group-field="id"]')).toBe(true);

  const gAgent=groupDlg.querySelector<HTMLSelectElement>('[data-group-field="agent"]')!;
  gAgent.focus();
  gAgent.value='pi';
  gAgent.dispatchEvent(new win.Event('change',{bubbles:true}));
  expect(doc.activeElement===groupDlg.querySelector('[data-group-field="agent"]')).toBe(true);

  const gModel=groupDlg.querySelector<HTMLSelectElement>('[data-group-field="model"]')!;
  gModel.focus();
  gModel.value='magpie/auto/claude-opus-5-5';
  gModel.dispatchEvent(new win.Event('change',{bubbles:true}));
  expect(doc.activeElement===groupDlg.querySelector('[data-group-field="model"]')).toBe(true);

  // 填写并提交新增一个模型组，再测编辑模型组 cancel 回焦
  const gId=groupDlg.querySelector<HTMLInputElement>('[data-group-field="id"]')!;
  gId.value='pool-a';gId.dispatchEvent(new win.Event('input',{bubbles:true}));
  const gLabel=groupDlg.querySelector<HTMLInputElement>('[data-group-field="label"]')!;
  gLabel.value='主力池';gLabel.dispatchEvent(new win.Event('input',{bubbles:true}));
  click('#submit-group-dialog');
  expect(doc.querySelector('dialog.task-dialog')).toBeNull();
  expect(doc.activeElement===addGroupBtn()).toBe(true);

  const editGroupBtn=()=>doc.querySelector<HTMLButtonElement>('button[data-edit-group="pool-a"]')!;
  editGroupBtn().focus();
  editGroupBtn().click();
  const editGroupDlg=doc.querySelector<HTMLDialogElement>('dialog.task-dialog')!;
  expect(doc.activeElement===editGroupDlg.querySelector('[data-group-field="label"]')).toBe(true);
  editGroupDlg.dispatchEvent(new win.Event('cancel',{cancelable:true}));
  expect(doc.querySelector('dialog.task-dialog')).toBeNull();
  expect(doc.activeElement===editGroupBtn()).toBe(true);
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
