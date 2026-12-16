import {expect,test} from 'bun:test';
import {Window} from 'happy-dom';
import type {Config} from './draft';

function makeV11ConfigWithGroup():Config {
 const a={agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high'};
 const b={agent:'pi',model:'magpie/auto/claude-opus-5-5',effort:'high'};
 return {
  version:11,
  dispatch:{parallel:4,max_turns:100},
  model_families:{},
  groups:{
   'coding-pool':{
    label:'编码池',
    routing:'order',
    members:[{...a},{...b}],
    off:[],
   },
  },
  work:{
   planning:{...a,fallbacks:[],label:'规划',hint:'拆需求、定方案'},
   frontend:{...a,fallbacks:[],group:'coding-pool',label:'前端开发',hint:'写页面代码'},
  },
  review:{
   implementation:{standards:{...a,candidates:[]},spec:{...a,candidates:[]}},
   'whole-change':{standards:{...a,candidates:[]},spec:{...a,candidates:[]}},
  },
  modes:{},
 };
}

test('设置页无障碍属性：模型组绑定 select、成员调序按钮、组展开与使用说明折叠控件',async()=>{
 const win=new Window(),doc=win.document;
 const initial=makeV11ConfigWithGroup();
 const call=async(name:string,...args:unknown[])=>{
  if(name==='Host.AppInfo')return {config_path:'/tmp/a11y-settings.json',config_kind:'test'};
  if(name==='Host.ReadConfig')return {file_state:'ready',config:structuredClone(initial),base_hash:'h1',cells:{}};
  if(name==='Host.ProbeCapabilities')return {
   request_id:args[0],
   observed_at:'now',
   gateway:{status:'ok'},
   sources:{pi:{status:'ok',next_step:''}},
   capabilities:{pi:{binary:true,models:{'magpie/auto/gpt-6.1-sol':['high'],'magpie/auto/claude-opus-5-5':['high']}}},
  };
  throw Error(name);
 };
 Object.assign(globalThis,{window:win,document:doc,navigator:win.navigator,mygo:{call}});
 doc.body.innerHTML='<div id="app"></div>';
 try {
  await import('./main?settings-a11y');
  await new Promise(r=>setTimeout(r,30));

  // 1. select.group-bind-select 含工作名与绑定用途
  const planningBind=doc.querySelector<HTMLSelectElement>('select.group-bind-select[data-bind-group="planning"]')!;
  const frontendBind=doc.querySelector<HTMLSelectElement>('select.group-bind-select[data-bind-group="frontend"]')!;
  expect(planningBind).not.toBeNull();
  expect(frontendBind).not.toBeNull();
  expect(planningBind.getAttribute('aria-label')).toContain('规划');
  expect(planningBind.getAttribute('aria-label')).toContain('绑定模型组');
  expect(frontendBind.getAttribute('aria-label')).toContain('前端开发');
  expect(frontendBind.getAttribute('aria-label')).toContain('绑定模型组');

  // 2. button[data-group-expand] 切换 aria-expanded 且 aria-controls 指向成员容器稳定 ID
  const expandBtn=()=>doc.querySelector<HTMLButtonElement>('button[data-group-expand="coding-pool"]')!;
  expect(expandBtn().getAttribute('aria-expanded')).toBe('false');
  const membersId=expandBtn().getAttribute('aria-controls')!;
  expect(membersId).toBe('group-members-coding-pool');
  expect(doc.getElementById(membersId)).toBeNull();

  expandBtn().click();
  expect(expandBtn().getAttribute('aria-expanded')).toBe('true');
  const membersEl=doc.getElementById(membersId);
  expect(membersEl).not.toBeNull();
  expect(membersEl!.classList.contains('fallbacks')).toBe(true);

  // 3. 模型组成员 ↑ / ↓ 按钮有本地化 aria-label 与 title，标明方向、组名和成员序号
  const up0=membersEl!.querySelector<HTMLButtonElement>('button[data-group-member="coding-pool"][data-action="up"][data-index="0"]')!;
  const down0=membersEl!.querySelector<HTMLButtonElement>('button[data-group-member="coding-pool"][data-action="down"][data-index="0"]')!;
  const up1=membersEl!.querySelector<HTMLButtonElement>('button[data-group-member="coding-pool"][data-action="up"][data-index="1"]')!;
  const down1=membersEl!.querySelector<HTMLButtonElement>('button[data-group-member="coding-pool"][data-action="down"][data-index="1"]')!;
  for(const [btn,dir,idx] of [[up0,'上移','成员 1'],[down0,'下移','成员 1'],[up1,'上移','成员 2'],[down1,'下移','成员 2']] as const){
   expect(btn.getAttribute('aria-label')).toContain(dir);
   expect(btn.getAttribute('aria-label')).toContain('编码池');
   expect(btn.getAttribute('aria-label')).toContain(idx);
   expect(btn.getAttribute('title')).toContain(dir);
   expect(btn.getAttribute('title')).toContain('编码池');
   expect(btn.getAttribute('title')).toContain(idx);
  }

  expandBtn().click();
  expect(expandBtn().getAttribute('aria-expanded')).toBe('false');
  expect(doc.getElementById(membersId)).toBeNull();

  // 4. button#help 切换 aria-expanded 且 aria-controls 指向 aside#help-panel
  const helpBtn=()=>doc.querySelector<HTMLButtonElement>('button#help')!;
  expect(helpBtn().getAttribute('aria-expanded')).toBe('false');
  expect(helpBtn().getAttribute('aria-controls')).toBe('help-panel');
  expect(doc.getElementById('help-panel')).toBeNull();

  helpBtn().click();
  expect(helpBtn().getAttribute('aria-expanded')).toBe('true');
  const helpPanel=doc.getElementById('help-panel');
  expect(helpPanel).not.toBeNull();
  expect(helpPanel!.classList.contains('help-panel')).toBe(true);

  helpBtn().click();
  expect(helpBtn().getAttribute('aria-expanded')).toBe('false');
  expect(doc.getElementById('help-panel')).toBeNull();
 } finally {
  await win.happyDOM.close();
 }
});
