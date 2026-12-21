import {test,expect} from 'bun:test';
import {Window} from 'happy-dom';
import {readFileSync} from 'fs';
import {GRAPH_GEOMETRY} from './board-graph';

// 经真实入口 main.ts 启动；外部边界只有 Host（mygo.call）。
const sample=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/board.json',import.meta.url),'utf8'));
const config={version:7,work:Object.fromEntries(['planning','design','frontend','backend','testing','research','coordinator'].map(n=>[n,{agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high',fallbacks:[]}])),review:Object.fromEntries(['implementation','whole-change'].map(s=>[s,Object.fromEntries(['standards','spec'].map(a=>[a,{agent:'pi',model:'magpie/auto/gpt-6.1-sol',effort:'high',candidates:[]}]))])),modes:{}};
let boardCalls=0;
let linearCalls=0;
let answer:()=>Promise<unknown>=()=>Promise.resolve(sample);
let linearAnswer:(manual:boolean)=>Promise<unknown>=()=>answer();
let release:()=>void=()=>{};
const win=new Window({width:1440,height:900}),doc=win.document;
Object.assign(globalThis,{window:win,document:doc,navigator:win.navigator,mygo:{call:async(name:string,...args:unknown[])=>{
 if(name==='Host.ReadBoard'){boardCalls++;return answer();}
 if(name==='Host.RefreshBoardLinear'){linearCalls++;return linearAnswer(Boolean(args[0]));}
 if(name==='Host.AppInfo')return {config_path:'/tmp/dd672/model-roles.json'};
 if(name==='Host.ReadConfig')return {file_state:'ready',config,base_hash:'hash',cells:{}};
 throw Error(name);
}}});
// 第一次读取挂起，好看到“读取中”。
answer=()=>new Promise(r=>{release=()=>r(sample);});
doc.body.innerHTML='<div id="app"></div>';
await import('./main?dd672');
const settle=()=>new Promise(r=>setTimeout(r,20));
const q=<T extends Element=HTMLElement>(s:string)=>doc.querySelector<T>(s as never) as T|null;
const board=()=>q('#board-view')!;
const settings=()=>q('#settings-view')!;
const click=(el:Element|null)=>{expect(el).not.toBeNull();(el as HTMLElement).click();};
const button=(text:string)=>[...board().querySelectorAll('button')].find(b=>b.textContent===text)??null;

test('S8 启动先显示读取中，随后三栏：左栏按仓库列 Epic，中栏 Epic→MMF→票，右栏第一张票',async()=>{
 expect(board().hidden).toBe(false);
 expect(settings().hidden).toBe(true);
 expect(board().textContent).toContain('读取中');
 answer=()=>Promise.resolve(sample);release();await settle();
 const left=q('#board-left')!;
 expect(left.textContent).toContain('example/dispatch');
 expect(left.textContent).toContain('DEMO-1');
 expect(left.textContent).toContain('DEMO-3');
 const center=q('.board-center')!;
 expect(center.querySelector('.graph-root')!.textContent).toBe('DEMO-1');
 const first=sample.repos[0].epics[0].mmfs[0];
 expect(center.querySelector('.graph-mmf')!.textContent).toContain(first.title);
 expect(center.querySelectorAll('.graph-ticket').length).toBe(first.tickets.length);
 expect(q('#board-right')!.querySelector('h2')!.textContent).toBe(`DEMO-1 · ${first.map} · ${first.tickets[0].id}`);
 expect(q('#board-right')!.textContent).toContain(first.tickets[0].title);
});

test('S8 设置进原配置页，返回看板保留选择',async()=>{
 const pickId=sample.repos[0].epics[0].mmfs[0].tickets[2].id;
 click(q(`[data-ticket="${pickId}"]`));
 click(button('设置'));
 expect(board().hidden).toBe(true);
 expect(settings().hidden).toBe(false);
 expect(settings().querySelector('h1')!.textContent).toBe('模型设置');
 expect(settings().querySelector('#refresh')).not.toBeNull();
 const before=boardCalls;
 click(q('#btn-back-board'));await settle();
 expect(boardCalls).toBe(before+1);
 expect(board().hidden).toBe(false);
 expect(settings().hidden).toBe(true);
 expect(q('#board-right')!.querySelector('h2')!.textContent).toBe(`DEMO-1 · dispatch-rules · ${pickId}`);
 expect(q(`[data-ticket="${pickId}"]`)!.classList.contains('selected')).toBe(true);
});

test('S9 读取超时显示读取失败与原因；重试回到读取中；失败态回前台重读',async()=>{
 const reason='看板读取超时（5 秒）';
 answer=()=>Promise.reject(Error(reason));
 window.dispatchEvent(new win.Event('focus'));await settle();
 expect(q('.board-failed')!.textContent).toContain('读取失败');
 expect(q('.board-reason')!.textContent).toBe(reason);
 answer=()=>new Promise(r=>{release=()=>r(sample);});
 click(button('重试'));
 expect(board().textContent).toContain('读取中');
 expect(q('.board-failed')).toBeNull();
 answer=()=>Promise.reject(Error(reason));release();await settle();
 expect(q('.board-grid')).not.toBeNull();
 window.dispatchEvent(new win.Event('focus'));await settle();
 expect(q('.board-reason')!.textContent).toBe(reason);
 answer=()=>Promise.resolve(sample);
 const before=boardCalls;
 window.dispatchEvent(new win.Event('focus'));await settle();
 expect(boardCalls).toBe(before+1);
 expect(q('.board-failed')).toBeNull();
 expect(q('.board-grid')).not.toBeNull();
});

// 栏宽来自样式表：按 data-left/data-right 取 grid-template-columns，中栏是 minmax(0,1fr) 那一列。
const sheet=new win.CSSStyleSheet();sheet.replaceSync(readFileSync(new URL('./style.css',import.meta.url),'utf8'));
function columns(grid:Element):string {
 let best='',score=-1;
 for(const rule of sheet.cssRules){const r=rule as CSSStyleRule;
  if(!r.selectorText||!r.style.getPropertyValue('grid-template-columns'))continue;
  if(!grid.matches(r.selectorText))continue;
  const s=(r.selectorText.match(/\[|\./g)||[]).length;
  if(s>=score){score=s;best=r.style.getPropertyValue('grid-template-columns');}
 }
 return best.replace(/\s+/g,' ');
}
// 每条依赖连线的两端落在对应卡片的边上。
function linksAligned() {
 const cards=new Map([...doc.querySelectorAll<HTMLElement>('.graph-ticket')].map(c=>[`${c.dataset.map}/${c.dataset.ticket}`,{x:Number(c.dataset.x),y:Number(c.dataset.y)}]));
 const paths=[...doc.querySelectorAll('path[data-dep]')];
 expect(paths.length).toBeGreaterThan(0);
 for(const p of paths){
  const [from,to]=p.getAttribute('data-dep')!.split('>');
  const map=p.getAttribute('data-map');
  const a=cards.get(`${map}/${from}`)!,b=cards.get(`${map}/${to}`)!;
  const nums=p.getAttribute('d')!.match(/-?\d+(\.\d+)?/g)!.map(Number);
  expect(nums[0]).toBe(a.x+GRAPH_GEOMETRY.ticketW);
  expect(nums[1]).toBeCloseTo(a.y+GRAPH_GEOMETRY.ticketH/2,2);
  expect(nums[nums.length-2]).toBe(b.x);
  expect(nums[nums.length-1]).toBeCloseTo(b.y+GRAPH_GEOMETRY.ticketH/2,2);
 }
}

test('S22 1440 宽：收起左栏中栏变宽；收起右栏中栏占满、选择保持、连线对齐；右栏收起时点票自动展开；展开左栏复原',()=>{
 expect(win.innerWidth).toBe(1440);
 const grid=()=>q('.board-grid')!;
 const selected=q<HTMLElement>('.graph-ticket.selected')!.dataset.ticket!;
 expect(columns(grid())).toBe('260px minmax(0,1fr) 320px');
 click(button('收起左栏'));
 expect(q('#board-left')!.hidden).toBe(true);
 expect(columns(grid())).toBe('minmax(0,1fr) 320px');
 click(button('收起右栏'));
 expect(q('#board-right')!.hidden).toBe(true);
 expect(columns(grid())).toBe('minmax(0,1fr)');
 expect(q<HTMLElement>('.graph-ticket.selected')!.dataset.ticket).toBe(selected);
 linksAligned();
 const other=[...doc.querySelectorAll<HTMLElement>('.graph-ticket')].find(c=>c.dataset.ticket!==selected)!;
 const id=other.dataset.ticket!;
 click(other);
 expect(q('#board-right')!.hidden).toBe(false);
 expect(q('#board-right h2')!.textContent).toBe(`DEMO-1 · dispatch-rules · ${id}`);
 expect(columns(grid())).toBe('minmax(0,1fr) 320px');
 click(button('展开左栏'));
 expect(q('#board-left')!.hidden).toBe(false);
 expect(columns(grid())).toBe('260px minmax(0,1fr) 320px');
 expect(q<HTMLElement>('.graph-ticket.selected')!.dataset.ticket).toBe(id);
 linksAligned();
});

test('S11 悬停 4 层 MMF 中的票只高亮上下游链，点 MMF 与点票切换中栏选中态',async()=>{
 answer=()=>Promise.resolve(sample);
 window.dispatchEvent(new win.Event('focus'));await settle();

 const ticket05=q<HTMLElement>('.graph-ticket[data-ticket="05"]')!;
 ticket05.dispatchEvent(new win.MouseEvent('mouseover',{bubbles:true}));
 expect(q('.graph')!.classList.contains('has-hover')).toBe(true);
 expect([...doc.querySelectorAll<HTMLElement>('.graph-ticket.chain')].map(el=>el.dataset.ticket).sort()).toEqual(['02','05','07','08','10','11','12']);
 expect([...doc.querySelectorAll<HTMLElement>('.graph-ticket.dimmed')].map(el=>el.dataset.ticket).sort()).toEqual(['01','03','04','06','09']);

 ticket05.dispatchEvent(new win.MouseEvent('mouseout',{bubbles:true,relatedTarget:q('.board-center')}));
 expect(q('.graph')!.classList.contains('has-hover')).toBe(false);
 expect(doc.querySelectorAll('.graph-ticket.dimmed').length).toBe(0);

 click(q('.graph-mmf'));
 expect(q('.graph-mmf')!.classList.contains('selected')).toBe(true);
 expect(q('.graph-ticket.selected')).toBeNull();

 click(q('.graph-ticket[data-ticket="07"]'));
 expect(q('.graph-mmf')!.classList.contains('selected')).toBe(false);
 expect(q('.graph-ticket.selected')!.dataset.ticket).toBe('07');
});

test('S16 通过重新读取快照切换执行中动画：A 停止并显示待收口，B 出现虚线环',async()=>{
 const baseLane={role:'backend',agent:'pi',model:'gpt-6.1-sol',worktree:null,branch:null,blocked_reason:null,updated_at:'2026-01-15T12:00:00+00:00'};
 const snap=(a:{state:string;group:string;live:string;executing:boolean},b:{state:string;group:string;live:string;executing:boolean})=>({
  schema:1,generated_at:'2026-01-15T12:00:00+00:00',lanes_root:'/fixture/lanes',
  repos:[{name:'example/dispatch',epics:[{key:'DEMO-1',url:null,title:'Unknown',ended:false,mmfs:[{
   map:'dispatch-rules',title:'交付规则',stage:'implement',halt:null,links:{plan_review:null,merge_review:null,linear:null},
   updated_at:'2026-01-15T12:00:00+00:00',direct_lanes:[],executing:false,
   tickets:[
    {id:'A',title:'票 A',deps:[],stage:'implement',lane:{...baseLane,lane_id:'a',state:a.state,group:a.group,live:a.live},executing:a.executing,linear:null},
    {id:'B',title:'票 B',deps:['A'],stage:'implement',lane:{...baseLane,lane_id:'b',state:b.state,group:b.group,live:b.live},executing:b.executing,linear:null},
   ],
  }]}]}],inbox:[],probes:[],errors:[],
 });
 answer=()=>Promise.resolve(snap({state:'running',group:'active',live:'working',executing:true},{state:'created',group:'active',live:'unknown',executing:false}));
 window.dispatchEvent(new win.Event('focus'));await settle();
 expect(q('[data-ticket="A"] .exec-ring')).not.toBeNull();
 expect(q('[data-ticket="A"]')!.textContent).toContain('执行中');
 expect(q('[data-ticket="B"] .exec-ring')).toBeNull();

 answer=()=>Promise.resolve(snap({state:'terminal',group:'review',live:'unknown',executing:false},{state:'running',group:'active',live:'working',executing:true}));
 window.dispatchEvent(new win.Event('focus'));await settle();
 expect(q('[data-ticket="A"] .exec-ring')).toBeNull();
 expect(q('[data-ticket="A"]')!.textContent).toContain('待收口');
 expect(q('[data-ticket="B"] .exec-ring')).not.toBeNull();
 expect(q('[data-ticket="B"]')!.textContent).toContain('执行中');
});

test('S18 4 层超宽图首次打开与切 Epic 可见根与第一层 MMF，点第 4 层票后滚动到该票',async()=>{
 answer=()=>Promise.resolve(sample);
 window.dispatchEvent(new win.Event('focus'));await settle();

 const center=q<HTMLElement>('.board-center')!;
 Object.defineProperty(center,'clientWidth',{value:600,configurable:true});
 Object.defineProperty(center,'clientHeight',{value:500,configurable:true});

 expect(center.scrollLeft).toBe(0);
 const graphW=parseFloat(q<HTMLElement>('.graph')!.style.width);
 expect(graphW).toBeGreaterThan(600);
 expect(Number(q<HTMLElement>('.graph-root')!.dataset.x)).toBe(0);
 expect(Number(q<HTMLElement>('.graph-mmf')!.dataset.x)+GRAPH_GEOMETRY.mmfW).toBeLessThan(600);

 // 点第 4 层票（10），视口滚动到该票可见
 click(q<HTMLElement>('.graph-ticket[data-ticket="10"]'));
 const afterClickCenter=q<HTMLElement>('.board-center')!;
 const card10=q<HTMLElement>('.graph-ticket[data-ticket="10"]')!;
 const x10=Number(card10.dataset.x);
 expect(afterClickCenter.scrollLeft).toBeGreaterThan(0);
 expect(x10).toBeGreaterThanOrEqual(afterClickCenter.scrollLeft);
 expect(x10+GRAPH_GEOMETRY.ticketW).toBeLessThanOrEqual(afterClickCenter.scrollLeft+600);

 // 切到另一个 Epic（DEMO-3），视口回到根与第一层 MMF
 const otherEpic=[...doc.querySelectorAll<HTMLElement>('.board-entry')].find(b=>b.dataset.group?.includes('DEMO-3'))!;
 click(otherEpic);
 const afterSwitchCenter=q<HTMLElement>('.board-center')!;
 expect(afterSwitchCenter.scrollLeft).toBe(0);
 expect(afterSwitchCenter.scrollTop).toBe(0);
 expect(q('.graph-root')!.textContent).toContain('DEMO-3');
 expect(q('.graph-mmf')).not.toBeNull();
});

test('S6 全部合入的 Epic 在默认折叠的“已结束”组，有 running 票的 Epic 默认展开',async()=>{
 answer=()=>Promise.resolve(sample);
 window.dispatchEvent(new win.Event('focus'));await settle();

 const demo1Btn=[...doc.querySelectorAll<HTMLElement>('.board-entry')].find(b=>b.dataset.group?.includes('DEMO-1'))!;
 click(demo1Btn);

 const demo1Wrap=q<HTMLElement>('.board-epic[data-epic="example/dispatch|DEMO-1"]')!;
 expect(demo1Wrap.dataset.expanded).toBe('true');
 expect(demo1Wrap.querySelector<HTMLElement>('.epic-mmfs')!.hidden).toBe(false);

 const ended=q<HTMLDetailsElement>('details[data-board-ended]')!;
 expect(ended.open).toBe(false);
 expect(ended.textContent).toContain('DEMO-3');

 ended.open=true;
 ended.dispatchEvent(new win.Event('toggle'));
 expect(q<HTMLDetailsElement>('details[data-board-ended]')!.open).toBe(true);
});

test('S10 选中某票后快照变更，失焦再 focus/visibilitychange 重读保留选中并更新右栏阶段；所选票消失退回该 Epic 第一张票',async()=>{
 const base=structuredClone(sample);
 answer=()=>Promise.resolve(base);
 window.dispatchEvent(new win.Event('focus'));await settle();

 click(q('.graph-ticket[data-ticket="05"]'));
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 05');
 expect(q('#board-right .stage-step.current')!.getAttribute('data-stage')).toBe('implement');

 const updated=structuredClone(base);
 updated.repos[0].epics[0].mmfs[0].tickets.find((t:{id:string})=>t.id==='05')!.stage='integrate';
 answer=()=>Promise.resolve(updated);

 Object.defineProperty(doc,'visibilityState',{value:'hidden',configurable:true});
 doc.dispatchEvent(new win.Event('visibilitychange'));
 await settle();
 expect(q('#board-right .stage-step.current')!.getAttribute('data-stage')).toBe('implement');

 Object.defineProperty(doc,'visibilityState',{value:'visible',configurable:true});
 doc.dispatchEvent(new win.Event('visibilitychange'));
 await settle();
 expect(q('.graph-ticket.selected')!.dataset.ticket).toBe('05');
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 05');
 expect(q('#board-right .stage-step.current')!.getAttribute('data-stage')).toBe('integrate');

 const removed=structuredClone(updated);
 removed.repos[0].epics[0].mmfs[0].tickets=removed.repos[0].epics[0].mmfs[0].tickets.filter((t:{id:string})=>t.id!=='05');
 answer=()=>Promise.resolve(removed);
 window.dispatchEvent(new win.Event('focus'));await settle();
 expect(q('.graph-ticket.selected')!.dataset.ticket).toBe('01');
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 01');
});

test('S11 切 Epic/MMF/票时中右栏同步，七步条、现场与链接对应所选对象，“更多现场信息”默认折叠且无写按钮',async()=>{
 answer=()=>Promise.resolve(sample);
 window.dispatchEvent(new win.Event('focus'));await settle();

 click(q('.board-mmf-entry[data-map="dispatch-rules"]'));
 expect(q('.graph-mmf.selected')!.dataset.map).toBe('dispatch-rules');
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules');
 expect(q('#board-right .stage-step.current')!.getAttribute('data-stage')).toBe('implement');
 expect(q('#board-right .detail-links')!.innerHTML).toContain('/fixture/artifacts/plan-review.html');
 expect(q<HTMLDetailsElement>('#board-right details.detail-more')!.open).toBe(false);
 expect([...doc.querySelectorAll('#board-right button:not(.detail-chip):not([data-board="open-link"])')].map(b=>b.textContent)).toEqual(['收起']);

 click(q('.graph-ticket[data-ticket="01"]'));
 expect(q('.graph-ticket.selected')!.dataset.ticket).toBe('01');
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 01');
 expect(q('#board-right .stage-step.current')!.getAttribute('data-stage')).toBe('integrate');
 expect(q('#board-right .detail-links')!.innerHTML).toContain('DEMO-11');
 expect(q<HTMLDetailsElement>('#board-right details.detail-more')!.open).toBe(false);
 expect([...doc.querySelectorAll('#board-right button:not(.detail-chip):not([data-board="open-link"])')].map(b=>b.textContent)).toEqual(['收起']);
});

test('Inbox 的零散票汇成默认收起的节点，保留正式 Spec 和直接定位',async()=>{
 const mixed=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/probed.json',import.meta.url),'utf8'));
 mixed.inbox[0].kind='spec';
 mixed.inbox[1].kind='item';
 answer=()=>Promise.resolve(mixed);
 window.dispatchEvent(new win.Event('focus'));await settle();
 click(q('.inbox-select[data-map="check-notices"]'));
 const summary=()=>q('.graph-loose');
 const toggle=()=>q('.board-col-head .board-summary-toggle');
 expect(summary()?.textContent).toContain('2 条目');
 expect(summary()!.getAttribute('aria-expanded')).toBe('false');
 expect(toggle()!.textContent).toContain('零散票');
 expect(q('.graph-mmf[data-map="check-notices"]')).not.toBeNull();
 expect(q('.graph-mmf[data-map="repair-input"]')).toBeNull();
 click(toggle());
 expect(summary()!.getAttribute('aria-expanded')).toBe('true');
 expect(q('.graph-links [data-link$=">repair-input"]')!.getAttribute('d')).toStartWith(`M${parseFloat(summary()!.style.left)+GRAPH_GEOMETRY.mmfW} `);
 expect(q('.graph-mmf[data-map="repair-input"]')).not.toBeNull();
 expect(q('.graph-mmf[data-map="reconcile"]')).not.toBeNull();
 click(q('.graph-mmf[data-map="repair-input"]'));
 expect(q('#board-right .detail-title')!.textContent).toBe('修复输入');
 click(summary());
 expect(q('.graph-mmf[data-map="repair-input"]')).toBeNull();
 click(q('.inbox-select[data-map="repair-input"]'));
 expect(summary()!.getAttribute('aria-expanded')).toBe('true');
 expect(toggle()!.getAttribute('aria-expanded')).toBe('true');
 expect(q('.graph-mmf.selected')!.getAttribute('data-map')).toBe('repair-input');
});

test('S19 通过真实入口加载 probed 样本，Inbox 三条展示完整字段且点选同步中右栏',async()=>{
 const probed=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/probed.json',import.meta.url),'utf8'));
 answer=()=>Promise.resolve(probed);
 window.dispatchEvent(new win.Event('focus'));await settle();

 const inboxItems=[...doc.querySelectorAll<HTMLElement>('.board-inbox .inbox-item')];
 expect(inboxItems.length).toBe(3);
 expect(inboxItems[0]!.classList.contains('is-executing')).toBe(true);
 expect(inboxItems[0]!.querySelector('.inbox-repo')!.textContent).toBe('example/dispatch');
 expect(inboxItems[0]!.querySelector('.inbox-attribution')!.textContent).toBe('待归属');
 expect(inboxItems[0]!.querySelector('.inbox-status')!.textContent).toBe('执行中');
 expect(inboxItems[0]!.querySelector<HTMLAnchorElement>('.inbox-link')!.getAttribute('href')).toBe('https://linear.app/example/issue/DEMO-6');

 click(inboxItems[1]!.querySelector('.inbox-select'));
 expect(q('.graph-root')!.textContent).toBe('Inbox');
 expect(q('.graph-mmf.selected')!.dataset.map).toBe('repair-input');
 expect(q('#board-right .detail-title')!.textContent).toBe('修复输入');
 expect(q('#board-right .detail-sub')!.textContent).toContain('example/publisher');
 expect(q('#board-right .detail-sub')!.textContent).toContain('待归属');
});

test('Inbox 以条目计数，零散 issue 不显示 MMF 或 Spec 步骤',async()=>{
 const mixed=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/probed.json',import.meta.url),'utf8'));
 mixed.inbox[0].kind='spec';
 mixed.inbox[1].kind='item';
 answer=()=>Promise.resolve(mixed);
 window.dispatchEvent(new win.Event('focus'));await settle();
 click(q('.inbox-select[data-map="repair-input"]'));
 expect(q<HTMLElement>('.graph-root')!.dataset.meta).toBe('3 条目');
 expect(q('#board-right h2')!.textContent).toBe('条目');
 expect(q('#board-right .stage-bar')).toBeNull();
 click(q('.inbox-select[data-map="'+mixed.inbox[0].map+'"]'));
 expect(q('#board-right h2')!.textContent).toBe('MMF');
 expect(q('#board-right .stage-bar')).not.toBeNull();
});

test('同个 Epic 已归档和已合入的 MMF 合成一个默认收起的节点',async()=>{
 const mixed=structuredClone(sample);
 const active=mixed.repos[0].epics[0].mmfs[0];
 mixed.repos[0].epics[0].mmfs=[active,
  {...structuredClone(active),map:'archived-mmf',title:'归档交付',archived_at:'2026-11-25T00:18:14Z'},
  {...structuredClone(active),map:'merged-mmf',title:'已合入交付',stage:'merged'}];
 answer=()=>Promise.resolve(mixed);
 window.dispatchEvent(new win.Event('focus'));await settle();
 click(q('.board-entry[data-group$="DEMO-1"]'));
 const summary=()=>q('.graph-finished');
 const toggle=()=>q('.board-col-head .board-summary-toggle');
 const card=(map:string)=>q(`.graph-mmf[data-map="${map}"]`);
 const pathTo=(map:string)=>q(`.graph-links [data-link$=">${map}"]`)!.getAttribute('d')!;
 expect(summary()!.textContent).toContain('2 MMF');
 expect(toggle()!.textContent).toContain('已结束');
 expect(toggle()!.closest('.board-center')).toBeNull();
 expect(toggle()!.getAttribute('aria-expanded')).toBe('false');
 const summaryPosition=summary()!.getAttribute('style');
 const summaryRight=parseFloat(summary()!.style.left)+GRAPH_GEOMETRY.mmfW;
 expect(q('.graph-mmf[data-map="archived-mmf"]')).toBeNull();
 expect(q('.graph-mmf[data-map="merged-mmf"]')).toBeNull();
 expect(q('.graph-mmf[data-map="'+active.map+'"]')).not.toBeNull();
 const activePath=pathTo(active.map);
 click(toggle());
 expect(toggle()!.getAttribute('aria-expanded')).toBe('true');
 expect(summary()!.getAttribute('aria-expanded')).toBe('true');
 expect(summary()!.getAttribute('style')).toBe(summaryPosition);
 expect(pathTo(active.map)).toBe(activePath);
 for(const map of ['archived-mmf','merged-mmf']){
  expect(parseFloat(card(map)!.style.left)).toBeGreaterThan(summaryRight);
  expect(pathTo(map)).toStartWith(`M${summaryRight} `);
  const ticketEdge=q(`.e-root[data-map="${map}"]`)!;
  expect(ticketEdge.getAttribute('d')).toStartWith(`M${parseFloat(card(map)!.style.left)+GRAPH_GEOMETRY.mmfW} `);
 }
 click(q('.graph-mmf[data-map="archived-mmf"]'));
 expect(q('#board-right .detail-title')!.textContent).toBe('归档交付');
 click(summary());
 expect(summary()!.getAttribute('aria-expanded')).toBe('false');
 expect(toggle()!.getAttribute('aria-expanded')).toBe('false');
 expect(summary()!.getAttribute('style')).toBe(summaryPosition);
 expect(q('.graph-mmf[data-map="archived-mmf"]')).toBeNull();
 expect(q('#board-right .detail-title')!.textContent).not.toBe('归档交付');
});

test('S12/R3 快照 errors 在左栏独立“读取失败”分组显示 map 名与原因原文，正常 map 不受影响；errors 为空时不显示该分组',async()=>{
 const withErrors=structuredClone(sample);
 withErrors.errors=[{map:'tkada-jb416',reason:'缺少可读的 driver.json 与 registry'}];
 answer=()=>Promise.resolve(withErrors);
 window.dispatchEvent(new win.Event('focus'));await settle();

 const left=q('#board-left')!;
 const errSection=left.querySelector<HTMLElement>('.board-errors');
 expect(errSection).not.toBeNull();
 expect(errSection!.hidden).toBe(false);
 expect(errSection!.textContent).toContain('读取失败');
 expect(errSection!.textContent).toContain('1');
 expect(errSection!.textContent).toContain('tkada-jb416');
 expect(errSection!.textContent).toContain('缺少可读的 driver.json 与 registry');
 expect(errSection!.querySelectorAll('button').length).toBe(0);
 expect(q('.board-failed')).toBeNull();
 expect(left.textContent).toContain('DEMO-1');
 click([...doc.querySelectorAll<HTMLElement>('.board-entry')].find(b=>b.dataset.group?.includes('DEMO-1'))??null);
 expect(q('.graph-mmf[data-map="dispatch-rules"]')).not.toBeNull();

 const withoutErrors=structuredClone(sample);
 withoutErrors.errors=[];
 answer=()=>Promise.resolve(withoutErrors);
 window.dispatchEvent(new win.Event('focus'));await settle();

 expect(q('#board-left .board-errors')).toBeNull();
 expect(q('#board-left')!.textContent).not.toContain('读取失败');
 expect(q('.graph-mmf[data-map="dispatch-rules"]')).not.toBeNull();
});

test('DD-668 溢出与窄窗口布局集成验证：长标题/长标识符/长错误原因完整可读，状态行与全称阶段条不丢失，栏宽 260/320 且窄窗口有适配规则',async()=>{
 const longTitle='生产只读带 ANALYZE 补测素材 1/7 日基线、表规模与方案 A 计划形状（已完成，JB-459 超长中英文混排）';
 const longId='map_delivery_pipeline_dd668_super_long_identifier_without_spaces_0123456789abcdef';
 const longReason='driver.json 解析失败：Expecting value at line 1 column 1 ' + 'unbroken_diagnostic_token_1234567890'.repeat(3);
 const overflowSnap=structuredClone(sample);
 overflowSnap.repos[0].epics[0].mmfs[0].tickets[0].title=longTitle;
 overflowSnap.repos[0].epics[0].mmfs[0].tickets[0].lane.lane_id=longId;
 overflowSnap.errors=[{map:longId,reason:longReason}];
 answer=()=>Promise.resolve(overflowSnap);
 window.dispatchEvent(new win.Event('focus'));await settle();

 expect(columns(q('.board-grid')!)).toBe('260px minmax(0,1fr) 320px');
 const card=q<HTMLElement>('.graph-ticket[data-ticket="01"]')!;
 expect(card.getAttribute('title')).toContain(longTitle);
 expect(card.querySelector('.tk-st')!.textContent).toBeTruthy();
 expect(q('#board-right .detail-title')!.textContent).toBe(longTitle);
 expect([...doc.querySelectorAll('#board-right .stage-step .step-label')].map(s=>s.textContent?.trim())).toEqual(['spec','tickets','实施','集成','审查','Merge Review','合入']);
 expect(q('#board-left .board-error-map')!.textContent).toBe(longId);
 expect(q('#board-left .board-error-reason')!.textContent).toBe(longReason);

 // 窄窗口（≤1000px）存在针对 .board-grid 的媒体查询适配规则
 const hasNarrowRule=[...sheet.cssRules].some(rule=>{
  if(rule.type!==4)return false;
  const m=rule as CSSMediaRule;
  const cond=(m.conditionText||m.media?.mediaText||'').replace(/\s+/g,'');
  return cond.includes('max-width:1000px')&&[...m.cssRules].some(sr=>(sr as CSSStyleRule).selectorText?.includes('.board-grid'));
 });
 expect(hasNarrowRule).toBe(true);
});

test('DD-668 visual-fix-2 项1交互：Inbox 在左栏顶部默认折叠，点击展开控件切换展开与收起，R6 进行中 Epic 保持默认展开',async()=>{
 const probed=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/probed.json',import.meta.url),'utf8'));
 answer=()=>Promise.resolve(probed);
 window.dispatchEvent(new win.Event('focus'));await settle();

 const sections=[...doc.querySelectorAll<HTMLElement>('#board-left .board-left-body > *')];
 expect(sections[0]!.classList.contains('board-inbox')).toBe(true);

 const toggle=q<HTMLButtonElement>('#board-left [data-board="toggle-inbox"]');
 expect(toggle).not.toBeNull();
 expect(toggle!.getAttribute('aria-expanded')).toBe('false');
 expect(q<HTMLElement>('#board-left .board-inbox .inbox-list')!.hidden).toBe(true);

 // R6：有 running 票的 Epic 依然默认展开
 expect(q<HTMLElement>('#board-left .board-epic[data-epic="example/dispatch|DEMO-1"]')!.dataset.expanded).toBe('true');

 click(toggle);
 expect(q<HTMLButtonElement>('#board-left [data-board="toggle-inbox"]')!.getAttribute('aria-expanded')).toBe('true');
 expect(q<HTMLElement>('#board-left .board-inbox .inbox-list')!.hidden).toBe(false);

 click(q('#board-left [data-board="toggle-inbox"]'));
 expect(q<HTMLButtonElement>('#board-left [data-board="toggle-inbox"]')!.getAttribute('aria-expanded')).toBe('false');
 expect(q<HTMLElement>('#board-left .board-inbox .inbox-list')!.hidden).toBe(true);
});

test('DD-668 visual-fix-3 项10-17交互：右栏头部路径、上游芯片点击切换选中票与三行链接区',async()=>{
 answer=()=>Promise.resolve(sample);
 window.dispatchEvent(new win.Event('focus'));await settle();

 click(q('.graph-ticket[data-ticket="04"]'));
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 04');
 expect(q('#board-right .detail-sub')).toBeNull();
 const upChip=q<HTMLButtonElement>('#board-right .detail-rel button.detail-chip[data-ticket="01"]');
 expect(upChip).not.toBeNull();
 click(upChip);
 expect(q('.graph-ticket.selected')!.dataset.ticket).toBe('01');
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 01');
 expect(doc.querySelectorAll('#board-right .detail-links > *').length).toBe(3);
});

test('旧快照（无 archived_at 与 kind）兼容旧行为：进行中 Epic 无已结束汇总、保留 fix-3 右栏结构，Inbox 可正常点选',async()=>{
 const legacy=structuredClone(sample);
 expect('archived_at' in legacy.repos[0].epics[0].mmfs[0]).toBe(false);
 expect('kind' in legacy.inbox[0]).toBe(false);
 answer=()=>Promise.resolve(legacy);
 window.dispatchEvent(new win.Event('focus'));await settle();

 expect(q('.graph-finished')).toBeNull();
 expect(q('.board-col-head .board-summary-toggle')).toBeNull();
 expect(q('.graph-mmf[data-map="dispatch-rules"]')).not.toBeNull();
 click(q('.graph-ticket[data-ticket="01"]'));
 expect(q('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 01');
 expect(q('#board-right .stage-bar')).not.toBeNull();
 expect(doc.querySelectorAll('#board-right .detail-links > *').length).toBe(3);

 click(q('.inbox-select[data-map="repair-input"]'));
 expect(q('.graph-root')!.textContent).toBe('Inbox');
 expect(q('.graph-mmf.selected')!.dataset.map).toBe('repair-input');
 expect(q('#board-right h2')!.textContent).toBe('条目');
 expect(q('#board-right .stage-bar')).toBeNull();
});

test('SP-01/SP-02/SP-03/SP-04/SP-10/SP-13 回归：前台刷新保选、本地审阅页走宿主打开、仅已结束组默认折叠、悬停 MMF 突出链路、坏 schema 1 进失败态、返回看板带箭头',async()=>{
 // SP-13：设置页返回看板按钮文案带冻结箭头
 expect(doc.querySelector('#btn-back-board')!.textContent).toBe('← 返回看板');

 // SP-01：所选票的 MMF 变为 merged 后前台刷新仍保留原票选中
 const twoMmf=structuredClone(sample);
 const sibling=structuredClone(twoMmf.repos[0].epics[0].mmfs[0]);
 sibling.map='still-active';
 twoMmf.repos[0].epics[0].mmfs.push(sibling);
 let current=twoMmf;
 const opened:string[]=[];
 const box=doc.createElement('div');
 doc.body.append(box);
 const {BoardView}=await import('./board-view');
 const v=new BoardView(box as unknown as HTMLElement,{
  read:async()=>current,
  openSettings(){},
  openLink(href:string){opened.push(href);},
 });
 await v.load();
 (box.querySelector('.graph-ticket[data-ticket="05"]') as HTMLElement).click();
 expect(box.querySelector('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 05');

 // SP-02：点击本地 Plan Review 按钮调用 host.openLink
 (box.querySelector('button[data-board="open-link"]') as HTMLElement).click();
 expect(opened).toEqual(['/fixture/artifacts/plan-review.html']);

 // SP-04：悬停 MMF 突出该 MMF 及其票，旁支 MMF 与其票加 dimmed
 const hoveredMmf=box.querySelector('.graph-mmf[data-map="dispatch-rules"]')!;
 const siblingMmf=box.querySelector('.graph-mmf[data-map="still-active"]')!;
 const siblingTicket=box.querySelector('.graph-ticket[data-map="still-active"]')!;
 hoveredMmf.dispatchEvent(new win.MouseEvent('mouseover',{bubbles:true}));
 expect(siblingMmf.classList.contains('dimmed')).toBe(true);
 expect(siblingTicket.classList.contains('dimmed')).toBe(true);
 expect(hoveredMmf.classList.contains('chain')).toBe(true);

 // SP-01 刷新
 current=structuredClone(twoMmf);
 current.repos[0].epics[0].mmfs[0].stage='merged';
 current.repos[0].epics[0].mmfs[0].tickets.find((t:{id:string})=>t.id==='05')!.stage='merged';
 v.rereadOnFocus();
 await settle();
 expect(box.querySelector('#board-right h2')!.textContent).toBe('DEMO-1 · dispatch-rules · 05');

 // SP-03：仅有已结束 Epic 时，启动不自动展开已结束组
 const onlyEnded=structuredClone(sample);
 onlyEnded.repos=onlyEnded.repos.map((r:{name:string;epics:{ended:boolean}[]})=>({...r,epics:r.epics.filter(e=>e.ended)})).filter((r:{epics:unknown[]})=>r.epics.length);
 onlyEnded.inbox=[];
 const boxEnded=doc.createElement('div');
 doc.body.append(boxEnded);
 const vEnded=new BoardView(boxEnded as unknown as HTMLElement,{read:async()=>onlyEnded,openSettings(){}});
 await vEnded.load();
 expect((boxEnded.querySelector('details[data-board-ended]') as HTMLDetailsElement).open).toBe(false);

 // SP-10：坏 schema 1 内部结构进入失败态且不抛异常
 const boxBad=doc.createElement('div');
 doc.body.append(boxBad);
 const vBad=new BoardView(boxBad as unknown as HTMLElement,{read:async()=>({schema:1,repos:[{}],inbox:[]}),openSettings(){}});
 await vBad.load();
 expect(vBad.state.kind).toBe('failed');
 expect(boxBad.querySelector('.board-failed')).not.toBeNull();
 box.remove();boxEnded.remove();boxBad.remove();
});

test('DD-676 S10/S11/S12/S13 与缺少 mcporter：无缓存先按 M1 渲染并更新、失败降级/沿用旧缓存、冷却跳过与并发去重、更新后悬停点选保选',async()=>{
 const linearSample=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/board-linear.json',import.meta.url),'utf8'));
 const linearFailed=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/board-linear-failed.json',import.meta.url),'utf8'));
 const {BoardView}=await import('./board-view');

 // S10：无缓存且更新失败 → 显示“未接上 Linear，显示本机数据”，Linear 字段 Unknown，图与 M1 相同
 const m1Base=structuredClone(sample);
 const box10=doc.createElement('div');
 doc.body.append(box10);
 const v10=new BoardView(box10 as unknown as HTMLElement,{
  read:async()=>m1Base,
  refreshLinear:async()=>linearFailed,
  openSettings(){},
 });
 await v10.load();
 await settle();
 expect(box10.querySelector('.board-linear-status')!.textContent).toContain('未接上 Linear，显示本机数据');
 expect(box10.querySelector('.board-linear-status')!.textContent).toContain('Linear 暂不可用');
 expect(box10.querySelector('.graph-root')!.textContent).toBe('DEMO-1');
 expect(box10.querySelector('.detail-linear-status')).toBeNull();

 // S10b：已有成功缓存且更新超时 → 显示失败原因与上次获取时间，继续显示上次的 Linear 标题
 const cachedWithTimeout=structuredClone(linearSample);
 const box10b=doc.createElement('div');
 doc.body.append(box10b);
 const v10b=new BoardView(box10b as unknown as HTMLElement,{
  read:async()=>cachedWithTimeout,
  refreshLinear:async()=>{throw new Error('Linear 更新超时（125 秒）');},
  openSettings(){},
 });
 await v10b.load();
 await settle();
 await v10b.refreshLinear(true);
 expect(box10b.querySelector('.board-linear-status')!.textContent).toContain('Linear 更新超时（125 秒）');
 expect(box10b.querySelector('.board-linear-status')!.textContent).toContain('2026-11-27 04:00:00');
 expect(box10b.querySelector('.graph-root')!.textContent).toContain('交付看板');
 expect(box10b.querySelector('#board-right .detail-title')!.textContent).toBe('Linear 实施票');

 // S11 + S13：无缓存打开先按 M1 渲染并显示“未接上 Linear”，随即更新中，完成后出现 Linear 标题与“Linear 数据 <时间>”，保持选择且悬停点选按 M1 规则工作
 const box11=doc.createElement('div');
 doc.body.append(box11);
 const m1ForS11=structuredClone(linearFailed);
 delete m1ForS11.linear;
 let finishRefresh!:()=>void;
 const v11=new BoardView(box11 as unknown as HTMLElement,{
  read:async()=>m1ForS11,
  refreshLinear:()=>new Promise(r=>{finishRefresh=()=>r(linearSample);}),
  openSettings(){},
 });
 await v11.load();
 expect(box11.querySelector('.graph-root')!.textContent).toBe('DEMO-1');
 expect(box11.querySelector('.board-linear-status')!.textContent).toContain('未接上 Linear');
 expect(box11.querySelector('.board-linear-status')!.textContent).toContain('正在从 Linear 更新');
 expect(box11.querySelector<HTMLButtonElement>('.board-linear-btn')!.disabled).toBe(true);
 (box11.querySelector('.graph-ticket[data-ticket="02"]') as HTMLElement).click();
 expect(box11.querySelector('#board-right h2')!.textContent).toContain('02');
 finishRefresh();
 await settle();
 expect(box11.querySelector('.board-linear-status')!.textContent).toContain('Linear 数据 2026-11-27 04:00:00');
 expect(box11.querySelector<HTMLButtonElement>('.board-linear-btn')!.disabled).toBe(false);
 expect(box11.querySelector('.graph-root')!.textContent).toContain('交付看板');
 expect(box11.querySelector('.graph-ticket.selected')!.getAttribute('data-ticket')).toBe('02');
 // S13：更新成功后悬停与点击按 M1 规则工作、选择保持
 const t01=box11.querySelector<HTMLElement>('.graph-ticket[data-ticket="01"]')!;
 t01.dispatchEvent(new win.MouseEvent('mouseover',{bubbles:true}));
 expect(box11.querySelector('.graph')!.classList.contains('has-hover')).toBe(true);
 t01.dispatchEvent(new win.MouseEvent('mouseout',{bubbles:true,relatedTarget:box11.querySelector('.board-center')}));
 expect(box11.querySelector('.graph')!.classList.contains('has-hover')).toBe(false);
 t01.click();
 expect(box11.querySelector('.graph-ticket.selected')!.getAttribute('data-ticket')).toBe('01');
 expect(box11.querySelector('#board-right .detail-title')!.textContent).toBe('Linear 实施票');

 // S12：缓存 attempted_at 为 30 秒前、status=ok → 窗口回前台不启动更新；连点两次“从 Linear 更新”只启动一次、按钮置灰
 const freshSnap=structuredClone(linearSample);
 freshSnap.linear.attempted_at=new Date(Date.now()-30*1000).toISOString();
 freshSnap.linear.status='ok';
 let calls12=0;
 let release12!:()=>void;
 const box12=doc.createElement('div');
 doc.body.append(box12);
 const v12=new BoardView(box12 as unknown as HTMLElement,{
  read:async()=>freshSnap,
  refreshLinear:()=>{calls12++;return new Promise(r=>{release12=()=>r(freshSnap);});},
  openSettings(){},
 });
 await v12.load();
 await settle();
 expect(calls12).toBe(0);
 v12.rereadOnFocus();
 await settle();
 expect(calls12).toBe(0);
 const btn12=box12.querySelector<HTMLButtonElement>('.board-linear-btn')!;
 expect(btn12.disabled).toBe(false);
 btn12.click();
 expect(box12.querySelector<HTMLButtonElement>('.board-linear-btn')!.disabled).toBe(true);
 const p1=v12.refreshLinear(true);
 const p2=v12.refreshLinear(true);
 expect(p1).toBe(p2);
 expect(calls12).toBe(1);
 release12();
 await Promise.all([p1,p2]);
 expect(box12.querySelector<HTMLButtonElement>('.board-linear-btn')!.disabled).toBe(false);

 // 找不到 mcporter：显示原因，分别进入仅本地与沿用旧数据
 const missingLocal=structuredClone(linearFailed);
 missingLocal.linear.reason='找不到 mcporter，无法从 Linear 更新';
 const boxMc=doc.createElement('div');
 doc.body.append(boxMc);
 const vMc=new BoardView(boxMc as unknown as HTMLElement,{
  read:async()=>missingLocal,
  refreshLinear:async()=>missingLocal,
  openSettings(){},
 });
 await vMc.load();
 await settle();
 expect(boxMc.querySelector('.board-linear-status')!.textContent).toContain('找不到 mcporter');
 expect(boxMc.querySelector('.board-linear-status')!.textContent).toContain('未接上 Linear，显示本机数据');

 const missingKeepOld=structuredClone(linearSample);
 missingKeepOld.linear.status='failed';
 missingKeepOld.linear.reason='找不到 mcporter，无法从 Linear 更新';
 const boxMcOld=doc.createElement('div');
 doc.body.append(boxMcOld);
 const vMcOld=new BoardView(boxMcOld as unknown as HTMLElement,{
  read:async()=>missingKeepOld,
  refreshLinear:async()=>missingKeepOld,
  openSettings(){},
 });
 await vMcOld.load();
 await settle();
 expect(boxMcOld.querySelector('.board-linear-status')!.textContent).toContain('找不到 mcporter');
 expect(boxMcOld.querySelector('.board-linear-status')!.textContent).toContain('2026-11-27 04:00:00');
 expect(boxMcOld.querySelector('.graph-root')!.textContent).toContain('交付看板');

 box10.remove();box10b.remove();box11.remove();box12.remove();boxMc.remove();boxMcOld.remove();
});

test('P-1 R10 前端节流 60 秒按 attempted_at（含 failed/partial），手动不受冷却且在途复用',async()=>{
 const linearSample=JSON.parse(readFileSync(new URL('../../../skills/delivery-pipeline/scripts/board_samples/board-linear.json',import.meta.url),'utf8'));
 const {BoardView,isLinearFresh}=await import('./board-view');
 const now=Date.parse('2026-11-27T12:00:00Z');
 const ago=(sec:number)=>new Date(now-sec*1000).toISOString();

 // ok 缓存 90 秒前不再新鲜，应允许自动更新；failed/partial 缓存 30 秒前视为在冷却期内
 expect(isLinearFresh({status:'ok',fetched_at:ago(90),attempted_at:ago(90),reason:null},now)).toBe(false);
 expect(isLinearFresh({status:'ok',fetched_at:ago(30),attempted_at:ago(30),reason:null},now)).toBe(true);
 expect(isLinearFresh({status:'failed',fetched_at:null,attempted_at:ago(30),reason:'网络错误'},now)).toBe(true);
 expect(isLinearFresh({status:'partial',fetched_at:ago(30),attempted_at:ago(30),reason:'部分失败'},now)).toBe(true);
 expect(isLinearFresh({status:'failed',fetched_at:null,attempted_at:ago(90),reason:'网络错误'},now)).toBe(false);

 // ok 缓存 90 秒前：load() 自动触发 refreshLinear(false)
 const ok90=structuredClone(linearSample);
 ok90.linear.status='ok';
 ok90.linear.attempted_at=new Date(Date.now()-90*1000).toISOString();
 let ok90Calls=0;
 const boxOk90=doc.createElement('div');
 doc.body.append(boxOk90);
 const vOk90=new BoardView(boxOk90 as unknown as HTMLElement,{
  read:async()=>ok90,
  refreshLinear:async()=>{ok90Calls++;return ok90;},
  openSettings(){},
 });
 await vOk90.load();
 await settle();
 expect(ok90Calls).toBe(1);

 // failed 缓存 30 秒前：自动刷新跳过；手动触发仍发起，在途时自动/手动并发复用
 const fail30=structuredClone(linearSample);
 fail30.linear.status='failed';
 fail30.linear.attempted_at=new Date(Date.now()-30*1000).toISOString();
 fail30.linear.reason='暂不可用';
 let fail30Calls=0;
 let releaseFail30!:()=>void;
 const boxFail30=doc.createElement('div');
 doc.body.append(boxFail30);
 const vFail30=new BoardView(boxFail30 as unknown as HTMLElement,{
  read:async()=>fail30,
  refreshLinear:()=>{fail30Calls++;return new Promise(r=>{releaseFail30=()=>r(fail30);});},
  openSettings(){},
 });
 await vFail30.load();
 await settle();
 expect(fail30Calls).toBe(0);
 const pManual=vFail30.refreshLinear(true);
 const pAuto=vFail30.refreshLinear(false);
 expect(pManual).toBe(pAuto);
 expect(fail30Calls).toBe(1);
 releaseFail30();
 await Promise.all([pManual,pAuto]);

 // P-2：从 BoardView 点击候选卡，右栏展示依赖列表与只读说明
 const candBtn=boxOk90.querySelector<HTMLElement>('.graph-candidate[data-candidate="M2"]');
 expect(candBtn).not.toBeNull();
 candBtn!.click();
 expect(boxOk90.querySelector('#board-right .detail-cand-deps')!.textContent).toContain('M1 ──开工──▶ M2');
 expect(boxOk90.querySelector('#board-right .detail-cand-noaction')!.textContent).toContain('只读：不在这里开 map 或派票');

 boxOk90.remove();boxFail30.remove();
});

test('窄窗口（480px/720px）默认收起左右栏，只允许单侧抽屉展开，缩放进入窄窗口自动收起',async()=>{
 const {BoardView}=await import('./board-view');
 const origWidth=win.innerWidth;
 const setWidth=(w:number)=>Object.defineProperty(win,'innerWidth',{value:w,configurable:true});
 const box480=doc.createElement('div');
 const box720=doc.createElement('div');
 const boxResize=doc.createElement('div');
 doc.body.append(box480,box720,boxResize);
 try {
  setWidth(480);
  const v480=new BoardView(box480 as unknown as HTMLElement,{read:async()=>sample,openSettings(){}});
  await v480.load();
  expect(v480.left).toBe(false);
  expect(v480.right).toBe(false);
  expect(box480.querySelector<HTMLElement>('#board-left')!.hidden).toBe(true);
  expect(box480.querySelector<HTMLElement>('#board-right')!.hidden).toBe(true);
  expect(box480.querySelector<HTMLElement>('.board-grid')!.dataset.left).toBe('closed');
  expect(box480.querySelector<HTMLElement>('.board-grid')!.dataset.right).toBe('closed');

  box480.querySelector<HTMLButtonElement>('header [data-board="left"]')!.click();
  expect(v480.left).toBe(true);
  expect(v480.right).toBe(false);
  expect(box480.querySelector<HTMLElement>('#board-left')!.hidden).toBe(false);
  expect(box480.querySelector<HTMLElement>('#board-right')!.hidden).toBe(true);

  box480.querySelector<HTMLButtonElement>('header [data-board="right"]')!.click();
  expect(v480.left).toBe(false);
  expect(v480.right).toBe(true);
  expect(box480.querySelector<HTMLElement>('#board-left')!.hidden).toBe(true);
  expect(box480.querySelector<HTMLElement>('#board-right')!.hidden).toBe(false);

  box480.querySelector<HTMLButtonElement>('header [data-board="left"]')!.click();
  expect(v480.left).toBe(true);
  expect(v480.right).toBe(false);
  box480.querySelector<HTMLElement>('.graph-ticket[data-ticket="02"]')!.click();
  expect(v480.left).toBe(false);
  expect(v480.right).toBe(true);

  setWidth(720);
  const v720=new BoardView(box720 as unknown as HTMLElement,{read:async()=>sample,openSettings(){}});
  await v720.load();
  expect(v720.left).toBe(false);
  expect(v720.right).toBe(false);

  setWidth(1440);
  const vResize=new BoardView(boxResize as unknown as HTMLElement,{read:async()=>sample,openSettings(){}});
  await vResize.load();
  expect(vResize.left).toBe(true);
  expect(vResize.right).toBe(true);
  setWidth(480);
  win.dispatchEvent(new win.Event('resize'));
  expect(vResize.left).toBe(false);
  expect(vResize.right).toBe(false);
  expect(boxResize.querySelector<HTMLElement>('#board-left')!.hidden).toBe(true);
  expect(boxResize.querySelector<HTMLElement>('#board-right')!.hidden).toBe(true);
 } finally {
  setWidth(origWidth);
  box480.remove();box720.remove();boxResize.remove();
 }
});

test('样式表具备 860px/640px 覆层抽屉断点、顶栏换行及深浅色 WCAG 2.1 AA（≥4.5:1）语义色板',()=>{
 const css=readFileSync(new URL('./style.css',import.meta.url),'utf8');
 const mediaRules=[...sheet.cssRules].filter((r):r is CSSMediaRule=>r.type===4);
 const findMedia=(cond:string)=>mediaRules.find(m=>(m.conditionText||m.media?.mediaText||'').replace(/\s+/g,'').includes(cond));

 const m860=findMedia('max-width:860px');
 expect(m860).toBeDefined();
 const m860Rules=[...m860!.cssRules].filter((r):r is CSSStyleRule=>r.type===1);
 const grid860=m860Rules.find(r=>r.selectorText.includes('.board-grid'));
 expect(grid860?.style.getPropertyValue('grid-template-columns').replace(/\s+/g,'')).toBe('minmax(0,1fr)');
 const drawer860=m860Rules.find(r=>r.selectorText.includes('.board-left')&&r.selectorText.includes('.board-right'));
 expect(drawer860?.style.getPropertyValue('position')).toBe('absolute');

 const m640=findMedia('max-width:640px');
 expect(m640).toBeDefined();

 const topRules=[...sheet.cssRules].filter((r):r is CSSStyleRule=>r.type===1);
 const boardAppBar=topRules.find(r=>r.selectorText==='#board-view .app-bar');
 expect(boardAppBar?.style.getPropertyValue('flex-wrap')).toBe('wrap');

 const parseTokens=(scheme:'dark'|'light')=>{
  const m=css.match(new RegExp(`@media \\(prefers-color-scheme:${scheme}\\)\\{:root\\{([^}]+)\\}\\}`));
  expect(m).not.toBeNull();
  const map:Record<string,string>={};
  for(const part of m![1]!.split(';')){
   const i=part.indexOf(':');
   if(i>0)map[part.slice(0,i).trim()]=part.slice(i+1).trim();
  }
  return map;
 };
 const toRgb=(hex:string):[number,number,number]=>{
  const h=hex.replace('#','');
  const full=h.length===3?h.split('').map(c=>c+c).join(''):h;
  return [parseInt(full.slice(0,2),16),parseInt(full.slice(2,4),16),parseInt(full.slice(4,6),16)];
 };
 const luminance=(hex:string)=>{
  const [r,g,b]=toRgb(hex).map(v=>{const s=v/255;return s<=0.03928?s/12.92:((s+0.055)/1.055)**2.4;});
  return 0.2126*r!+0.7152*g!+0.0722*b!;
 };
 const contrast=(fg:string,bg:string)=>{
  const l1=luminance(fg),l2=luminance(bg);
  return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);
 };

 const ruleColor=(sel:string)=>topRules.find(r=>r.selectorText===sel)?.style.getPropertyValue('color')??'';
 expect(ruleColor('.mmf-edge-label.kind-start')).toContain('var(--edge-start-fg)');
 expect(ruleColor('.mmf-edge-label.kind-launch')).toContain('var(--edge-launch-fg)');
 expect(ruleColor('.tk-h')).toContain('var(--danger-fg');
 expect(ruleColor('.tk-st.st-awaiting_human')).toContain('var(--awaiting-fg)');
 expect(ruleColor('.tk-st.st-running')).toContain('var(--running-fg)');

 for(const scheme of ['dark','light'] as const){
  const t=parseTokens(scheme);
  expect(contrast(t['--edge-start-fg']!,t['--card']!)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(t['--edge-launch-fg']!,t['--card']!)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(t['--danger-fg']!,t['--red']!)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(t['--awaiting-fg']!,t['--card']!)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(t['--running-fg']!,t['--card']!)).toBeGreaterThanOrEqual(4.5);
 }
});
