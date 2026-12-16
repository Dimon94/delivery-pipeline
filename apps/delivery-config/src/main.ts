import {reviewPreviewText} from './copy';
import type {ReviewPreview} from './preview';
import {pickerView,moveActive} from './picker';
import {agentLabel,effortChangedText,modelSummary,modelLabel,toolOffText,bannerText,diffVerdict,effortLabel,copy,pickerCount,pickerUnavailable,pickerEfforts,applyTargetText,applyRefusalText,applyTriggerLabel,taskTypeErrorText,routingLabel,groupErrorText} from './copy';
import './style.css';
import {guide,shouldRereadOnFocus,type GuideInput} from './guide';
import {BoardView} from './board-view';
import {ModalDialogController,trapTabKey,type ModalDialogSpec} from './dialog-a11y';
import {captureFocusSnapshot,restoreFocusSnapshot,selectorForElement} from './focus-preserve';

import {budgetKeys,defaultBudget,type BudgetKey,Draft,settleProbe,cell,agentIds,GROUP_ROUTINGS,isGroupRef,type GroupRouting,type GroupValidationError,type TaskTypeValidationError,type EffortChange,type Cell,type ModelTriple,type Config,type Evidence,type ItemStatus,type ApplyRefusal} from './draft';
import {Editor,type Snapshot,type Outcome} from './editor';
import {instanceLabel,instanceTitle,isTestConfig,loadAppInfo,type AppInfo} from './appinfo';
let appInfo:AppInfo|undefined;
let appInfoLoaded=false; // 加载完成前标签留空，避免闪现“构建号未知”
let editor:Editor|undefined;
declare const mygo: {call<T>(name: string,...args:unknown[]): Promise<T>};
let draft:Draft|undefined;
let effortNote:EffortChange|undefined;
let picker:{path:string;query:string;source?:string;active?:string}|undefined;

let applyNotice:{from:string;reason:ApplyRefusal}|undefined;
let applying:{from:string;selected:Set<string>}|undefined;
type TaskDialogState =
 | {mode:'add';id:string;label:string;hint:string;agent:string;model:string;effort:string;error?:TaskTypeValidationError}
 | {mode:'edit';id:string;label:string;hint:string;error?:TaskTypeValidationError};
let taskDialog:TaskDialogState|undefined;
type GroupDialogState =
 | {mode:'add';id:string;label:string;routing:GroupRouting;agent:string;model:string;effort:string;error?:GroupValidationError}
 | {mode:'edit';id:string;label:string;routing:GroupRouting;error?:GroupValidationError};
let groupDialog:GroupDialogState|undefined;
const openGroups=new Set<string>();
let probeCounter=0;
// 设置页与看板各占一个容器；启动先进看板（DD-668 T1），设置页照常读取，只是先隐藏。
const shell = document.querySelector<HTMLDivElement>('#app')!;
shell.innerHTML='<div id="settings-view" hidden></div><div id="board-view"></div><div id="dialog-host"></div>';
const app = shell.querySelector<HTMLDivElement>('#settings-view')!;
const dialogHost = shell.querySelector<HTMLDivElement>('#dialog-host')!;
const modalDialogs = new ModalDialogController(dialogHost, app);
let restoreModalFocus = false;
const board = new BoardView(shell.querySelector<HTMLDivElement>('#board-view')!,{
 read:()=>mygo.call<unknown>('Host.ReadBoard'),
 refreshLinear:(manual:boolean)=>mygo.call<unknown>('Host.RefreshBoardLinear',manual),
 openSettings:()=>{board.show(false);app.hidden=false;},
 openLink:(target:string)=>mygo.call<void>('Host.OpenLocalFile',target),
});
function backToBoard(){closePicker(false,false);closeApply();modalDialogs.close();app.hidden=true;board.show(true);void board.load();}
let snapshot: Snapshot | undefined;
let message = copy.正在读取本机设置;
let help = false;
let diagnostic:unknown;
let diagnosing=false;
let reading = false;
let guideInput:GuideInput|undefined;
// 队列展开状态是纯 UI 状态，不进 Draft；重新渲染后保持。
const openQueues=new Set<string>();
const loadedMessage=bannerText({kind:'loaded'});
// 保存成功确认独立于 message：核对期间与核对完成后都保留，直到下一次编辑或读取。
let saved='';

const escape = (s: string) => s.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
const toolLabel=(agent:string)=>agentLabel(agent,draft?.evidence?.sources[agent]?.route);
const summary=(c:ModelTriple)=>modelSummary(c,draft?.evidence?.sources[c.agent]?.route);
function fields(c: Cell, path?:string) {
 if(!path)return `<div class="fields"><span class="pill" title="${escape(toolLabel(c.agent))}">${toolLabel(c.agent)}</span><span class="pill">${escape(modelLabel(c.model))}</span><span class="pill">${effortLabel(c.effort)}</span></div>`;
 const evidence=draft?.evidence;
 const levels=draft?.options(c) || [];
 function select(field:keyof ModelTriple,values:string[],label:(v:string)=>string,all:string[]=[]) {
  const current=c[field]; const entries=[...new Set([...(current?[current]:[]),...all,...values])];
  return `<select class="pill" title="${escape(label(current))}" aria-label="${escape(pathLabel(path!))} · ${{agent:copy.运行工具,model:copy.模型,effort:copy.思考程度}[field]}" data-path="${path}" data-field="${field}"><option value="" disabled ${!current?'selected':''}>${copy.请选择}</option>${entries.map(v=>`<option title="${escape(field==='agent'?(toolOffText(v,choices.find(a=>a.agent===v)?.reason).title||''):'')}" value="${escape(v)}" ${v===current?'selected':''} ${!values.includes(v)?'disabled':''}>${escape(label(v))}</option>`).join('')}</select>`;
 }
 const choices=draft?.agentChoices()||[];
 // 已选中却不可用的工具保持选中并标“工具不可用”；其余不可用工具写来源给的原因。
 const optionLabel=(v:string)=>{const ch=choices.find(a=>a.agent===v);if(!ch?.reason)return toolLabel(v);return toolLabel(v)+' · '+toolOffText(v,ch.reason,{evidence,selected:v===c.agent}).text;};
 const controls={agent:select('agent',choices.filter(a=>a.enabled).map(a=>a.agent),optionLabel,agentIds),model:`<button class="pill" data-path="${path}" data-field="model" aria-label="${escape(pathLabel(path))} · ${copy.模型}" aria-expanded="false" aria-haspopup="listbox" aria-controls="picker-results">${escape(modelLabel(c.model))}</button>`,effort:select('effort',levels,effortLabel)};
 return `<div class="fields">${(['agent','model','effort'] as const).map(field=>controls[field]).join('')}</div>`;
}
// 行内状态只由 Draft 的项状态决定（R4/R5）：可用、核对中、未核实都不写字；其余每项一句原因加一个处理动作。
function note(path:string,c:Cell):{why:string;action:string;field:keyof ModelTriple}|undefined {
 const st=itemStatus(path);
 if(st?.kind==='incomplete')return {why:copy.还没选完整,action:copy.去选择,field:!c.agent?'agent':!c.model?'model':'effort'};
 if(st?.kind==='tool_off')return {why:`${toolLabel(c.agent)} · ${toolOffText(c.agent,st.reason,{evidence:draft?.evidence,selected:true}).text}`,action:copy.换用其他工具,field:'agent'};
 if(st?.kind==='model_gone')return {why:copy.这个模型已不在可用清单里,action:copy.换一个模型,field:'model'};
 if(st?.kind==='effort_gone')return {why:copy.这个模型不支持当前思考程度,action:copy.换思考程度,field:'effort'};
}
const needsAction=(st?:ItemStatus)=>!!st&&st.kind!=='ok'&&st.kind!=='checking'&&st.kind!=='unverified';
const rowClass=(path:string)=>{const st=itemStatus(path);return st?.kind==='checking'?'checking':needsAction(st)?'flag':'';};
// R9：主选不可用时写明接替；只出现在主选行的提示里。
function takeoverText(path:string) {
 const t=draft?.status(path).takeover;
 if(!t)return '';
 if(t.kind==='fallback')return `${copy.主模型启动失败后会按顺序改用备用目前第一个可用的是备用} ${t.index+1}。`;
 if(t.kind==='none')return copy.没有可用备用新任务会启动失败;
 return `${copy.候选中} ${t.usable} ${copy.个可用}`;
}
// R10：队列折叠标签；k 为非可用项个数。
function queueChip(path:string) {
 const st=draft?.status(path);if(!st)return '';
 const k=st.queue.filter(needsAction).length,open=openQueues.has(path);
 return `<button class="qchip${k?' amber':''}" data-queue="${path}" aria-expanded="${open}">${open?'▾':'▸'} ${st.queueLabel} ${st.queue.length}${k?` · ${k} ${copy.项需处理}`:''}</button>`;
}
function foot(path:string,c:Cell,extra='') {
 const n=note(path,c);
 const refusal=applyNotice?.from===path?`<p class="row-foot" data-apply-status="${path}" role="status">${escape(applyRefusalText(applyNotice.reason,draft?.check))}</p>`:'';
 const effort=effortNote?.path===path?`<p class="row-foot effort-note" data-effort-note="${path}" role="status">${escape(effortChangedText(effortNote.from,effortNote.to))}</p>`:'';
 return effort+refusal+(n?`<p class="row-foot" title="${escape(itemStatus(path)?.kind==='tool_off'?(itemStatus(path) as Extract<ItemStatus,{kind:'tool_off'}>).reason:'')}">${escape(n.why.replace(/[。.]+$/,''))}。${escape(extra)}<button class="inline-action" data-focus="${path}" data-field="${n.field}">${n.action}</button></p>`:'');
}
function itemStatus(path:string):ItemStatus|undefined {
 if(!draft)return;
 const p=path.split('.'),isWork=p[0]==='work',offset=isWork?2:3;
 if(p[offset]===(isWork?'fallbacks':'candidates'))return draft.status(p.slice(0,offset).join('.')).queue[Number(p[offset+1])];
 return draft.status(path).primary;
}
function banner() {
 const check=draft?.check;
 if(check?.kind==='checking')return bannerText({kind:'checking'});
 if(check?.kind==='unreachable')return bannerText({kind:'unreachable',cause:check.cause==='gateway'?'gateway':'call'});
 // 全部可用时顶部安静：读取后的载入提示在已核对时不再显示（方案 A，用户故事 2）。
 if(check?.kind==='checked'&&message===loadedMessage)return '';
 return message;
}
const budgetLabels = {parallel: copy.并发任务上限, max_turns: copy.单次轮数上限};
function budgetSection(config: Config, disabled: boolean) {
 const values = config.dispatch ?? defaultBudget;
 const fields = budgetKeys.map(key =>    `<label class="budget-field"><span>${budgetLabels[key]}</span>
     <input data-budget="${key}" type="number" min="1" step="1" required
       value="${values[key]}" ${disabled ? 'disabled' : ''}></label>`);
 return `<section class="budget-section" aria-labelledby="budget-heading">
   <div class="section-label"><h2 id="budget-heading">${copy.执行预算}</h2><p>${copy.预算生效说明}</p></div>
   <div class="card budget-fields">${fields.join('')}</div></section>`;
}
function taskName(id:string, source?:Config):string {
 if(draft){
  if(source&&Object.hasOwn(source.work,id))return draft.taskMeta(id,source).label;
  if(Object.hasOwn(draft.config.work,id))return draft.taskMeta(id,draft.config).label;
  if(Object.hasOwn(draft.snapshot.work,id))return draft.taskMeta(id,draft.snapshot).label;
 }
 return id;
}
function pathLabel(path:string) {if(path.startsWith("dispatch."))return budgetLabels[path.slice(9) as BudgetKey];const p=path.split('.');if(p[0]==='group'){const g=draft?.groups()[p[1]!]?.label??p[1]!;return `${copy.模型组} · ${g}${p[2]==='members'?` · ${copy.成员} ${Number(p[3])+1}`:''}`;}return p[0]==='work'?taskName(p[1]!)+(p[2]==='fallbacks'?` · ${copy.备用} ${Number(p[3])+1}`:''): `${p[1]==='implementation'?copy.实施结果:copy.整体交付} · ${p[2]==='standards'?copy.代码规范:copy.需求符合度}${p[3]==='candidates'?` · ${copy.候选2} ${Number(p[4])+1}`:''}`;}
function ordered(c:Cell) {if(c.candidates)return summary(c)+`；${copy.候选}${c.candidates.length?c.candidates.map((v,i)=>`${i+1}. ${summary(v)}`).join(' → '):copy.空}`;return summary(c)+(c.fallbacks?`；${copy.备用2}${c.fallbacks.length?c.fallbacks.map((v,i)=>`${i+1}. ${summary(v)}`).join(' → '):copy.空}`:'');}
function changeSummary(config:Config,path:string) {
 if(path.startsWith("dispatch."))return String((config.dispatch??defaultBudget)[path.slice(9) as BudgetKey]);
 if(path.startsWith("group.")){
  const gid=path.slice(6);
  const g=(config.groups??{})[gid];
  if(!g)return config===draft?.snapshot?copy.无:copy.已删除;
  const addedTag=draft&&config===draft.config&&!Object.hasOwn(draft.snapshot.groups??{},gid)?`${copy.已新增} · `:'';
  const items=g.members.map((m,i)=>`${i+1}. ${isGroupRef(m)?`${copy.模型组}:${m.group}`:summary(m)}${g.off.includes(i)?`（${copy.已停用}）`:''}`).join(' → ');
  return `${addedTag}${g.label} · ${routingLabel(g.routing)}；${items}`;
 }
 if(path.startsWith("work.")){
  const id=path.slice(5);
  if(!Object.hasOwn(config.work,id))return config===draft?.snapshot?copy.无:copy.已删除;
  const meta=draft?draft.taskMeta(id,config):undefined;
  const metaChanged=draft&&Object.hasOwn(draft.snapshot.work,id)&&Object.hasOwn(draft.config.work,id)&&JSON.stringify(draft.taskMeta(id,draft.snapshot))!==JSON.stringify(draft.taskMeta(id,draft.config));
  const addedOrRemoved=draft&&(!Object.hasOwn(draft.snapshot.work,id)||!Object.hasOwn(draft.config.work,id));
  const prefix=meta&&(metaChanged||addedOrRemoved)?`${meta.label}${meta.hint?`（${meta.hint}）`:''}；`:'';
  const addedTag=draft&&config===draft.config&&!Object.hasOwn(draft.snapshot.work,id)?`${copy.已新增} · `:'';
  const entry=config.work[id]!;
  if(entry.group){
   const gLabel=(config.groups??{})[entry.group]?.label??entry.group;
   return `${addedTag}${prefix}${copy.使用模型组}：${gLabel}`;
  }
  return addedTag+prefix+ordered(cell(config,path));
 }
 return ordered(cell(config,path));
}
function queueFields(config:Config,path:string) {
 if(!openQueues.has(path))return '';
 const isWork=path.startsWith('work.');
 const attr=isWork?`data-work="${path.slice(5)}"`:`data-review="${path}"`;
 const listKey=isWork?'fallbacks':'candidates';
 const items=cell(config,path)[listKey]||[];
 const itemPrefix=isWork?copy.备用:copy.候选2;
 const addLabel=isWork?copy.添加备用:copy.添加候选;
 const promoteTitle=isWork?copy.设为工作主用提示:copy.设为检查主用提示;
 const hintText=isWork?copy.备用顺位提示:copy.候选顺位提示;
 const rows=items.map((c,i)=>{
  const itemPath=`${path}.${listKey}.${i}`;
  const orderBtns=items.length>1?`<button class="order-btn" ${attr} data-action="up" data-index="${i}" title="${escape(i===0?copy.上移为主模型:copy.上移一位)}" aria-label="${escape(`${copy.上移} · ${pathLabel(itemPath)}`)}">↑</button><button class="order-btn" ${attr} data-action="down" data-index="${i}" ${i===items.length-1?'disabled':''} title="${escape(copy.下移一位)}" aria-label="${escape(`${copy.下移} · ${pathLabel(itemPath)}`)}">↓</button>`:'';
  return `<div class="task-row ${rowClass(itemPath)}"><div class="fallback-head"><span class="fallback-index">${itemPrefix} ${i+1}</span><div class="fallback-actions"><button class="promote-btn" ${attr} data-action="promote" data-index="${i}" title="${escape(promoteTitle)}" aria-label="${escape(`${copy.设为主用} · ${pathLabel(itemPath)}`)}">${copy.设为主用}</button>${orderBtns}<button class="remove-btn" ${attr} data-action="remove" data-index="${i}" aria-label="${escape(`${copy.删除} · ${pathLabel(itemPath)}`)}">${copy.删除}</button></div></div>${fields(c,itemPath)}${foot(itemPath,c)}</div>`;
 }).join('');
 return `<div class="fallbacks">${rows}<div class="fallbacks-foot"><button class="add-queue" ${attr} data-action="add" aria-label="${escape(`${addLabel} · ${pathLabel(path)}`)}" ${draft?.canEdit().addToQueue?'':copy.title核对完成后才能新增}>＋ ${addLabel}</button><span class="fallbacks-hint">${escape(hintText)}</span></div></div>`;
}
let preview:ReviewPreview={};
let previewKey='';
let previewTimer:ReturnType<typeof setTimeout>|undefined;
let previewGeneration=0;
function schedulePreview() {
 const key=draft?.check.kind==='checked'?JSON.stringify([draft.config,draft.check.evidence]):'';
 if(key===previewKey)return;
 previewKey=key;preview={};const generation=++previewGeneration;
 clearTimeout(previewTimer);
 if(!key||!Object.values(draft!.config.review['whole-change']||{}).some(c=>c.candidates?.length))return;
 const candidate=draft!.candidate(),evidence=structuredClone(draft!.evidence);
 previewTimer=setTimeout(async()=>{
 try {const result=await mygo.call<ReviewPreview>('Host.PreviewReview',candidate,evidence);if(generation===previewGeneration){preview=result;render();}}
 catch {} // 保留等待提示，不沿用旧结论
 },180);
}
function previewField(path:string) {
 if(!path.startsWith('review.whole-change.')||!cell(draft!.config,path).candidates?.length)return '';
 const result=preview[path.split('.')[2] as keyof ReviewPreview];
 const text=result?reviewPreviewText(result):{text:copy.核对完成后显示};
 return `<p class="review-preview" data-review-preview="${path}" title="${escape(text.title||'')}">${escape(text.text)}<small>${copy.按当前设置推算}</small></p>`;
}
async function syncModels() {
 if(!draft||!editor||editor.state.kind!=='draft'||reading||draft.check.kind==='checking')return;
 saved='';
 if(draft.changes().length){message=copy.同步前处理修改;render();return;}
 if(draft.config.version!==11){message=copy.同步需迁移;render();return;}
 const owner=draft,id=`sync-${Date.now()}-${++probeCounter}`;
 closePicker(false,false);closeApply();effortNote=undefined;message='';
 owner.beginProbe(id);render();
 try {
  const result=await mygo.call<{evidence:Evidence;preview:{config:Config;unresolved:string[]}}>('Host.PreviewSync',owner.snapshot,id);
  if(draft!==owner)return;
  if(settleProbe(owner,id,result.evidence)&&owner.evidence&&!owner.changes().length){
   const {config,unresolved}=result.preview;
   owner.config=config;
   const pending=unresolved.map(p=>pathLabel(p.replace(/^groups\./,'group.')));
   message=pending.length?`${pending.length} ${copy.同步未解决} ${pending.join('、')}`:owner.changes().length?'':copy.同步无变化;
   if(owner.changes().length){taskDialog=undefined;groupDialog=undefined;modalDialogs.setReturnFocus('#sync');}
   editor.preview(true);
  }
 } catch {
  if(draft!==owner)return;
  owner.failProbe(id);message=copy.同步失败;
 }
 render();
}
async function probe() {
 if(!draft)return;
 effortNote=undefined;
 const owner=draft;const id=`desktop-${Date.now()}-${++probeCounter}`;
 owner.beginProbe(id);render();
 try {const result=await mygo.call<Evidence>('Host.ProbeCapabilities',id);if(draft===owner)settleProbe(owner,id,result);}
 catch {if(draft===owner)owner.failProbe(id);}
 if(draft===owner)render();
}
function guideCard() {
 if(!guideInput||!appInfoLoaded)return '';
 const g=guide(guideInput,appInfo);
 return `<section class="card guide-card" aria-label="${copy.配置处理引导}"><h2>${escape(g.title)}</h2><p class="guide-detail">${escape(g.detail)}</p><h3>${copy.影响}</h3><p>${escape(g.impact)}</p><h3>${copy.下一步}</h3><p>${escape(g.next)}</p>${g.instruction?`<label for="guide-instruction">${copy.给AI助手的指令}</label><textarea id="guide-instruction" readonly>${escape(g.instruction)}</textarea>`:''}<div class="guide-actions">${g.instruction?`<button class="primary" id="copy-guide">${copy.复制指令}</button>`:''}<button class="plain" id="guide-reload" ${reading?'disabled':''}>${copy.重新读取}</button>${g.instruction?'<span id="copy-status" role="status"></span>':''}</div></section>`;
}
function taskDialogSpec(locked:boolean):ModalDialogSpec|null {
 if(!taskDialog||!draft||locked||reading)return null;
 const dialog=taskDialog;
 const isAdd=dialog.mode==='add';
 const title=isAdd?copy.新增任务类型:copy.编辑任务类型;
 let tripleFields='';
 if(dialog.mode==='add'){
  const choices=draft.agentChoices();
  const enabledAgents=choices.filter(a=>a.enabled).map(a=>a.agent);
  const models=dialog.agent&&draft.evidence?.sources[dialog.agent]?.status==='ok'?Object.keys(draft.evidence.capabilities[dialog.agent]?.models||{}):[];
  const efforts=dialog.agent&&dialog.model&&draft.evidence?.sources[dialog.agent]?.status==='ok'?(draft.evidence.capabilities[dialog.agent]?.models[dialog.model]||[]):[];
  const canPick=draft.canEdit().select;
  tripleFields=`<label class="task-dialog-field"><span>${copy.运行工具}</span><select data-task-field="agent" ${canPick?'':'disabled'}><option value="" ${!dialog.agent?'selected':''}>${copy.请选择}</option>${agentIds.map(a=>`<option value="${a}" ${dialog.agent===a?'selected':''} ${!enabledAgents.includes(a)?'disabled':''}>${escape(toolLabel(a))}</option>`).join('')}</select></label><label class="task-dialog-field"><span>${copy.模型}</span><select data-task-field="model" ${canPick&&models.length?'':'disabled'}><option value="" ${!dialog.model?'selected':''}>${copy.请选择}</option>${models.map(m=>`<option value="${escape(m)}" ${dialog.model===m?'selected':''}>${escape(modelLabel(m))}</option>`).join('')}</select></label><label class="task-dialog-field"><span>${copy.思考程度}</span><select data-task-field="effort" ${canPick&&efforts.length?'':'disabled'}><option value="" ${!dialog.effort?'selected':''}>${copy.请选择}</option>${efforts.map(e=>`<option value="${escape(e)}" ${dialog.effort===e?'selected':''}>${escape(effortLabel(e))}</option>`).join('')}</select></label>`;
 }
 const err=dialog.error?`<p class="task-dialog-error" role="alert">${escape(taskTypeErrorText(dialog.error))}</p>`:'';
 const html=`<h2 id="task-dialog-title">${escape(title)}</h2><div class="task-dialog-fields"><label class="task-dialog-field"><span>${copy.任务类型ID}</span><input data-task-field="id" value="${escape(dialog.id)}" placeholder="${escape(copy.任务类型ID示例)}" ${isAdd?'':'disabled'}></label><label class="task-dialog-field"><span>${copy.显示名称}</span><input data-task-field="label" value="${escape(dialog.label)}"></label><label class="task-dialog-field"><span>${copy.选用提示}</span><input data-task-field="hint" value="${escape(dialog.hint)}" placeholder="${escape(copy.选用提示示例)}"></label>${tripleFields}</div>${err}<div class="task-dialog-actions"><button class="plain" id="cancel-task-dialog">${copy.取消}</button><button class="primary" id="submit-task-dialog">${isAdd?copy.添加:copy.保存}</button></div>`;
 const dismiss=()=>{taskDialog=undefined;restoreModalFocus=true;render();};
 return {
  key:`task:${dialog.mode}:${isAdd?'new':dialog.id}`,
  className:'task-dialog',
  labelledBy:'task-dialog-title',
  html,
  onDismiss:dismiss,
  onBind:el=>{
   el.querySelector('#cancel-task-dialog')?.addEventListener('click',dismiss);
   el.querySelectorAll<HTMLInputElement|HTMLSelectElement>('[data-task-field]').forEach(input=>{
    const field=input.dataset.taskField!;
    if(input.tagName==='INPUT'){
     input.addEventListener('input',()=>{
      if(!taskDialog)return;
      if(field==='id'&&taskDialog.mode==='add')taskDialog.id=input.value;
      else if(field==='label')taskDialog.label=input.value;
      else if(field==='hint')taskDialog.hint=input.value;
     });
    } else {
     input.addEventListener('change',()=>{
      if(!taskDialog)return;
      if(taskDialog.mode==='add'){
       if(field==='agent'){taskDialog.agent=input.value;taskDialog.model='';taskDialog.effort='';render();}
       else if(field==='model'){
        taskDialog.model=input.value;
        const efforts=draft?.evidence?.capabilities[taskDialog.agent]?.models[taskDialog.model]||[];
        taskDialog.effort=efforts[0]||'';
        render();
       } else if(field==='effort'){taskDialog.effort=input.value;}
      }
     });
    }
   });
   el.querySelector('#submit-task-dialog')?.addEventListener('click',()=>{
    if(!taskDialog||!draft)return;
    if(taskDialog.mode==='add'){
     const res=draft.addTaskType({id:taskDialog.id,label:taskDialog.label,hint:taskDialog.hint,agent:taskDialog.agent,model:taskDialog.model,effort:taskDialog.effort});
     if(!res.ok){taskDialog.error=res.error;render();return;}
     saved='';effortNote=undefined;taskDialog=undefined;restoreModalFocus=true;render();
    } else {
     const res=draft.updateTaskTypeMeta(taskDialog.id,{label:taskDialog.label,hint:taskDialog.hint});
     if(!res.ok){taskDialog.error=res.error;render();return;}
     saved='';effortNote=undefined;taskDialog=undefined;restoreModalFocus=true;render();
    }
   });
  },
 };
}
function groupDialogSpec(locked:boolean):ModalDialogSpec|null {
 if(!groupDialog||!draft||locked||reading)return null;
 const dialog=groupDialog;
 const isAdd=dialog.mode==='add';
 const title=isAdd?copy.新增模型组:copy.编辑模型组;
 const routingOpts=GROUP_ROUTINGS.map(r=>`<option value="${r}" ${dialog.routing===r?'selected':''}>${escape(routingLabel(r))}</option>`).join('');
 let tripleFields='';
 if(dialog.mode==='add'){
  const choices=draft.agentChoices();
  const enabledAgents=choices.filter(a=>a.enabled).map(a=>a.agent);
  const models=dialog.agent&&draft.evidence?.sources[dialog.agent]?.status==='ok'?Object.keys(draft.evidence.capabilities[dialog.agent]?.models||{}):[];
  const efforts=dialog.agent&&dialog.model&&draft.evidence?.sources[dialog.agent]?.status==='ok'?(draft.evidence.capabilities[dialog.agent]?.models[dialog.model]||[]):[];
  const canPick=draft.canEdit().select;
  tripleFields=`<label class="task-dialog-field"><span>${copy.运行工具}</span><select data-group-field="agent" ${canPick?'':'disabled'}><option value="" ${!dialog.agent?'selected':''}>${copy.请选择}</option>${agentIds.map(a=>`<option value="${a}" ${dialog.agent===a?'selected':''} ${!enabledAgents.includes(a)?'disabled':''}>${escape(toolLabel(a))}</option>`).join('')}</select></label><label class="task-dialog-field"><span>${copy.模型}</span><select data-group-field="model" ${canPick&&models.length?'':'disabled'}><option value="" ${!dialog.model?'selected':''}>${copy.请选择}</option>${models.map(m=>`<option value="${escape(m)}" ${dialog.model===m?'selected':''}>${escape(modelLabel(m))}</option>`).join('')}</select></label><label class="task-dialog-field"><span>${copy.思考程度}</span><select data-group-field="effort" ${canPick&&efforts.length?'':'disabled'}><option value="" ${!dialog.effort?'selected':''}>${copy.请选择}</option>${efforts.map(e=>`<option value="${escape(e)}" ${dialog.effort===e?'selected':''}>${escape(effortLabel(e))}</option>`).join('')}</select></label>`;
 }
 const err=dialog.error?`<p class="task-dialog-error" role="alert">${escape(groupErrorText(dialog.error))}</p>`:'';
 const html=`<h2 id="group-dialog-title">${escape(title)}</h2><div class="task-dialog-fields"><label class="task-dialog-field"><span>${copy.模型组ID}</span><input data-group-field="id" value="${escape(dialog.id)}" placeholder="${escape(copy.模型组ID示例)}" ${isAdd?'':'disabled'}></label><label class="task-dialog-field"><span>${copy.显示名称}</span><input data-group-field="label" value="${escape(dialog.label)}"></label><label class="task-dialog-field"><span>${copy.路由策略}</span><select data-group-field="routing">${routingOpts}</select></label>${tripleFields}</div>${err}<div class="task-dialog-actions"><button class="plain" id="cancel-group-dialog">${copy.取消}</button><button class="primary" id="submit-group-dialog">${isAdd?copy.添加:copy.保存}</button></div>`;
 const dismiss=()=>{groupDialog=undefined;restoreModalFocus=true;render();};
 return {
  key:`group:${dialog.mode}:${isAdd?'new':dialog.id}`,
  className:'task-dialog',
  labelledBy:'group-dialog-title',
  html,
  onDismiss:dismiss,
  onBind:el=>{
   el.querySelector('#cancel-group-dialog')?.addEventListener('click',dismiss);
   el.querySelectorAll<HTMLInputElement|HTMLSelectElement>('[data-group-field]').forEach(input=>{
    const field=input.dataset.groupField!;
    if(input.tagName==='INPUT'){
     input.addEventListener('input',()=>{
      if(!groupDialog)return;
      if(field==='id'&&groupDialog.mode==='add')groupDialog.id=input.value;
      else if(field==='label')groupDialog.label=input.value;
     });
    } else {
     input.addEventListener('change',()=>{
      if(!groupDialog)return;
      if(field==='routing'){groupDialog.routing=input.value as GroupRouting;return;}
      if(groupDialog.mode==='add'){
       if(field==='agent'){groupDialog.agent=input.value;groupDialog.model='';groupDialog.effort='';render();}
       else if(field==='model'){
        groupDialog.model=input.value;
        const efforts=draft?.evidence?.capabilities[groupDialog.agent]?.models[groupDialog.model]||[];
        groupDialog.effort=efforts[0]||'';
        render();
       } else if(field==='effort'){groupDialog.effort=input.value;}
      }
     });
    }
   });
   el.querySelector('#submit-group-dialog')?.addEventListener('click',()=>{
    if(!groupDialog||!draft)return;
    if(groupDialog.mode==='add'){
     const members=groupDialog.agent&&groupDialog.model&&groupDialog.effort?[{agent:groupDialog.agent,model:groupDialog.model,effort:groupDialog.effort}]:[];
     const res=draft.addGroup({id:groupDialog.id,label:groupDialog.label,routing:groupDialog.routing,members});
     if(!res.ok){groupDialog.error=res.error;render();return;}
     openGroups.add(groupDialog.id);
     saved='';effortNote=undefined;groupDialog=undefined;restoreModalFocus=true;render();
    } else {
     const res=draft.updateGroup(groupDialog.id,{label:groupDialog.label,routing:groupDialog.routing});
     if(!res.ok){groupDialog.error=res.error;render();return;}
     saved='';effortNote=undefined;groupDialog=undefined;restoreModalFocus=true;render();
    }
   });
  },
 };
}
function diffDialogSpec(reviewing:boolean,syncPreview:boolean):ModalDialogSpec|null {
 if(!reviewing||!draft)return null;
 const html=`<h2 id="diff-dialog-title">${copy.核对修改}</h2>${syncPreview&&message?`<p>${escape(message)}</p>`:''}${draft.changes().map(p=>`<article><h3>${escape(pathLabel(p))}</h3><p>${copy.原来}${escape(changeSummary(draft!.snapshot,p))}</p><p>${copy.现在}${escape(changeSummary(draft!.config,p))}</p></article>`).join('')}<p>${diffVerdict(draft.valid())}。${copy.确认后保存保存期间不能继续修改}</p><button class="plain" id="back">${syncPreview?copy.取消同步:copy.返回继续修改}</button><button class="primary" id="save" ${draft.valid()?'':'disabled'}>${copy.确认保存设置}</button>`;
 const dismiss=()=>{if(syncPreview)message='';editor?.back();restoreModalFocus=true;render();};
 return {
  key:'diff-panel',
  className:'diff-panel',
  labelledBy:'diff-dialog-title',
  html,
  onDismiss:dismiss,
  onBind:el=>{
   el.querySelector('#back')?.addEventListener('click',dismiss);
   el.querySelector('#save')?.addEventListener('click',save);
  },
 };
}
function groupsSectionMarkup(locked:boolean) {
 if(!draft)return '';
 const gids=draft.groupIds();
 const allGroups=draft.groups();
 const rows=gids.length?gids.map(gid=>{
  const g=allGroups[gid]!;
  const activeCount=g.members.filter((_,i)=>!g.off.includes(i)).length;
  const rmCheck=draft!.canRemoveGroup(gid);
  const rmDisabled=locked||reading||!rmCheck.ok;
  const rmTitle=!rmCheck.ok&&rmCheck.reason==='group_in_use'?copy.模型组被引用:'';
  const expanded=openGroups.has(gid);
  const membersHtml=expanded?`<div class="fallbacks">${g.members.map((m,i)=>{
   const isOff=g.off.includes(i);
   const mPath=`group.${gid}.members.${i}`;
   const body=isGroupRef(m)?`<div class="group-binding-summary">${escape(copy.模型组)}：${escape(allGroups[m.group]?.label??m.group)}</div>`:fields(m,mPath);
   const orderBtns=g.members.length>1?`<button class="order-btn" data-group-member="${escape(gid)}" data-action="up" data-index="${i}" ${i===0?'disabled':''}>↑</button><button class="order-btn" data-group-member="${escape(gid)}" data-action="down" data-index="${i}" ${i===g.members.length-1?'disabled':''}>↓</button>`:'';
   return `<div class="task-row${isOff?' member-off':''}"><div class="fallback-head"><span class="fallback-index">${copy.成员} ${i+1}${isOff?` · ${copy.已停用}`:''}</span><div class="fallback-actions"><button class="plain task-action" data-group-member="${escape(gid)}" data-action="toggle_off" data-index="${i}" ${locked||reading?'disabled':''}>${isOff?copy.启用:copy.停用}</button>${orderBtns}<button class="remove-btn" data-group-member="${escape(gid)}" data-action="remove" data-index="${i}" ${g.members.length<=1||locked||reading?'disabled':''}>${copy.删除}</button></div></div>${body}</div>`;
  }).join('')}<div class="fallbacks-foot"><button class="add-queue" data-group-member="${escape(gid)}" data-action="add" ${draft!.canEdit().addToQueue?'':copy.title核对完成后才能新增}>＋ ${copy.添加成员}</button></div></div>`:'';
  return `<div class="task-row" data-group-row="${escape(gid)}"><span class="task-label"><span>${escape(g.label)}<small class="task-hint">${escape(routingLabel(g.routing))} · ${activeCount}/${g.members.length} ${copy.个启用}</small><button class="plain task-action" data-group-expand="${escape(gid)}">${g.members.length} ${copy.个成员}</button><button class="plain task-action" data-edit-group="${escape(gid)}" ${locked||reading?'disabled':''}>${copy.编辑}</button><button class="plain task-action task-remove" data-remove-group="${escape(gid)}" ${rmDisabled?'disabled':''} ${rmTitle?`title="${escape(rmTitle)}"`:''}>${copy.删除}</button></span></span></div>${membersHtml}`;
 }).join(''):`<p class="compact-note group-empty-note">${copy.没有模型组}</p>`;
 return `<details class="card" id="model-groups" ${document.querySelector<HTMLDetailsElement>("#model-groups")?.open?"open":""}><summary>${copy.高级模型组}</summary><section class="groups-section"><div class="section-label"><div><h2>${copy.模型组}</h2><p>${copy.模型组说明}</p></div><button class="plain" id="add-group" ${locked||reading?'disabled':''}>＋ ${copy.新增模型组}</button></div><div class="card">${rows}</div></section></details>`;
}
function render() {
 schedulePreview();
 const focusSnap=captureFocusSnapshot(app);
 const kind=editor?.state.kind;
 const locked=kind==='saving'||kind==='conflict'||kind==='uncertain'||kind==='preview';
 const reviewing=kind==='preview';
 const syncPreview=Boolean(editor?.state.kind==='preview'&&editor.state.sync);
 const config = draft?.config || null;
 if(diagnosing){modalDialogs.close();const diagEvidence=draft?.evidence?`<h2>${copy.核对结果}</h2><pre data-diagnostic="evidence">${escape(JSON.stringify({gateway:draft.evidence.gateway,sources:draft.evidence.sources},null,2))}</pre>`:'';app.innerHTML=`<main class="frame"><h1>${copy.独立诊断}</h1><p>${copy.此页包含配置工具的机器结果不会修改配置}</p><pre>${escape(JSON.stringify(diagnostic??snapshot,null,2))}</pre>${diagEvidence}<button id="close-diagnostic">${copy.返回设置}</button></main>`;document.querySelector('#close-diagnostic')!.addEventListener('click',()=>{diagnosing=false;render();});restoreFocusSnapshot(app,focusSnap);return;}
 const workIds=draft?.workIds()||[];
 const totalPaths=draft?.allPaths().length||0;
 const workRows=config?workIds.map(name=>{
  const meta=draft!.taskMeta(name);
  const removeCheck=draft!.canRemoveTaskType(name);
  const removeDisabled=locked||reading||!removeCheck.ok;
  const removeTitle=!removeCheck.ok&&removeCheck.reason==='last_task_type'?copy.至少保留一个任务类型:'';
  const entry=config.work[name]!;
  const bound=draft!.isGroupBound(name);
  const gids=draft!.groupIds();
  const allGroups=draft!.groups();
  const bindSelect=(gids.length||bound)?`<select class="group-bind-select" data-bind-group="${escape(name)}" ${locked||reading?'disabled':''}><option value="" ${!bound?'selected':''}>${copy.直接配置模型}</option>${gids.map(gid=>`<option value="${escape(gid)}" ${entry.group===gid?'selected':''}>${escape(copy.使用模型组)}：${escape(allGroups[gid]!.label)}</option>`).join('')}</select>`:'';
  const rightArea=bound?(()=>{
   const g=allGroups[entry.group!];
   const models=g?.members.flatMap((m,i)=>g.off.includes(i)?[]:[isGroupRef(m)?allGroups[m.group]?.label:summary(m)])??[];
   const active=models.length;
   const text=g?(active?`${copy.使用模型组}：${g.label} · ${models.join(" → ")}`:`${g.label} · ${copy.无启用成员}`):entry.group!;
   return `<div class="group-binding-summary">${escape(text)}</div>`;
  })():`${fields(entry,`work.${name}`)}${foot(`work.${name}`,entry,takeoverText(`work.${name}`))}`;
  return `<div class="task-row ${rowClass(`work.${name}`)}" data-task-row="${escape(name)}"><span class="task-label"><span>${escape(meta.label)}${meta.hint?`<small class="task-hint">${escape(meta.hint)}</small>`:''}${bound?'':queueChip(`work.${name}`)}${bindSelect}<button class="plain task-action" data-edit-task="${escape(name)}" ${locked||reading?'disabled':''}>${copy.编辑}</button><button class="plain task-action task-remove" data-remove-task="${escape(name)}" ${removeDisabled?'disabled':''} ${removeTitle?`title="${escape(removeTitle)}"`:''}>${copy.删除}</button>${!bound&&entry.agent&&entry.model&&entry.effort&&workIds.length>1?`<button class="plain apply-trigger" aria-label="${escape(applyTriggerLabel(meta.label))}" aria-haspopup="dialog" aria-expanded="false" data-apply-from="work.${escape(name)}">${copy.复制到其他工作}</button>`:''}</span></span>${rightArea}</div>${bound?'':queueFields(config,`work.${name}`)}`;
 }).join(''):'';
 const modeKeys=config?Object.keys(config.modes):[];

 app.innerHTML = `<header class="app-bar"><div class="app-brand">Pipeline</div><div class="app-location">${copy.设置模型设置}</div><div class="right"><button class="plain" id="btn-back-board">${copy.返回看板}</button><button class="plain" id="help">${copy.使用说明}</button></div></header><main class="frame"><div class="page-title"><div><h1>${copy.模型设置}</h1><p>${copy.调整每种工作使用的AI核对差异后保存}</p></div>${appInfoLoaded?`<span class="instance${isTestConfig(appInfo)?' test-config':''}" title="${escape(instanceTitle(appInfo))}">${escape(instanceLabel(appInfo))}</span>`:''}</div>${help?`<aside class="help-panel"><h2>${copy.使用说明}</h2><p>${copy.每行是一种工作依次显示运行工具模型和思考程度}</p><p>${copy.点模型格搜索或按来源选择备用会在主模型启动失败时依次接替}</p><p>${copy.改好后点击查看差异确认后保存新任务会使用新设置指定预设的任务和正}</p><p>${copy.遇到问题先按页面提示处理也可点击重新核对或打开诊断把结果交给AI}</p></aside>`:''}${guideCard()}${(!guideInput||reading)&&banner()?`<div class="notice${draft?.check.kind==='checked'||draft?.check.kind==='checking'||reading||kind==='saving'?' calm':''}" role="status">${escape(banner())}</div>`:''}${saved?`<div class="notice success" role="status">${escape(saved)}</div>`:''}${draft&&draft.attention()?`<div class="notice attention" role="status">${draft.attention()} ${copy.项设置需要处理其余} ${totalPaths-draft.attention()} ${copy.项可以正常使用}</div>`:''}${editor&&'retained' in editor.state&&editor.state.retained?`<aside class="notice"><h2>${copy.请人工核对后重新选择}</h2><p>${copy.当前页面以最新设置为起点上次修改仅供参考请逐项重新选择再查看差异}</p>${(editor.state.retained.changes()).map(p=>`<p>${escape(pathLabel(p))}：${copy.上次修改} ${escape(changeSummary((editor!.state as Extract<import('./editor').State,{kind:'draft'|'preview'}>).retained!.config,p))}；${copy.最新} ${escape(changeSummary(draft!.snapshot,p))}</p>`).join('')}</aside>`:''}${kind==='conflict'||kind==='uncertain'?`<aside class="notice"><h2>${kind==='conflict'?copy.设置已在别处更新:copy.保存结果待确认}</h2><p>${copy.修改还在请检查当前设置并人工核对不会自动重试或回滚}</p><button id="recover" ${reading?'disabled':''}>${kind==='conflict'?copy.读取最新设置并核对:copy.检查当前保存结果}</button></aside>`:''}${config?`<section class="work-section"><div class="section-label"><div><h2>${copy.工作模型}</h2><p>${copy.每种工作的当前设置}</p></div><div><button class="plain" id="sync">${copy.同步最新模型}</button><button class="plain" id="add-task-type" ${locked||reading?'disabled':''}>＋ ${copy.新增任务类型}</button></div></div><div class="card"><div class="table-head"><span>${copy.工作}</span><div class="fields"><span>${copy.运行工具}</span><span>${copy.模型}</span><span>${copy.思考程度}</span></div></div>${workRows}</div></section>${groupsSectionMarkup(locked)}<section class="review-section"><div class="section-label"><h2>${copy.结果检查}</h2><p>${copy.分别检查代码写法和需求完成情况}</p></div><div class="card"><div class="table-head"><span>${copy.检查}</span><div class="fields"><span>${copy.运行工具}</span><span>${copy.模型}</span><span>${copy.思考程度}</span></div></div>${['implementation','whole-change'].map((scope,i)=>`<section class="review-stage"><h3>${i?copy.整体交付:copy.实施结果} · ${i?copy.合并前看整体:copy.每张票写完后}</h3>${['standards','spec'].map(axis=>{const path=`review.${scope}.${axis}`;return `<div class="task-row ${rowClass(path)}"><span class="task-label"><span>${axis==='standards'?copy.代码规范:copy.需求符合度}<small class="task-hint">${axis==='standards'?copy.写法是否合规:copy.是否做到Spec的要求}</small>${queueChip(path)}</span></span>${fields(config.review[scope]![axis]!,path)}${foot(path,config.review[scope]![axis]!,takeoverText(path))}</div>${previewField(path)}${queueFields(config,path)}`;}).join('')}</section>`).join('')}</div></section>${budgetSection(config, Boolean(locked || reading || draft?.check.kind === 'checking'))}<details class="card read-only"><summary>${copy.其他设置仅查看}</summary><div class="readonly-body"><p class="compact-note">${copy.由初始化助手维护}${modeKeys.length} ${copy.组预设仅在任务明确指定时使用}</p>${modeKeys.length?`<div class="readonly-presets">${modeKeys.map(name=>`<div class="readonly-preset"><span class="preset-name">${escape(name)}</span></div>`).join('')}</div>`:`<p class="compact-note">${copy.没有命名预设}</p>`}</div></details>`:''}<footer class="footer"><span class="footer-status">${config?`${draft!.changes().length} ${copy.项修改待确认}`:copy.请按页面提示完成设置}</span>${config?`<button class="plain" id="refresh" ${draft!.check.kind==='checking'?'disabled':''}>${copy.重新核对}</button><button class="plain" id="undo" ${!draft!.changes().length?'disabled':''}>${copy.撤销修改}</button><button class="primary" id="diff" ${!draft!.changes().length?'disabled':''}>${copy.查看差异}</button>`:''}<button class="plain" id="reload" ${reading?'disabled':''}>${copy.重新读取}</button><button class="text-button" id="diagnostic">${copy.打开诊断}</button></footer></main>`;
 document.querySelector('#add-task-type')?.addEventListener('click',()=>{
  closePicker(false,false);closeApply();groupDialog=undefined;
  modalDialogs.setReturnFocus('#add-task-type');
  taskDialog={mode:'add',id:'',label:'',hint:'',agent:'',model:'',effort:''};
  render();
 });
 document.querySelectorAll<HTMLButtonElement>('button[data-edit-task]').forEach(button=>button.addEventListener('click',()=>{
  closePicker(false,false);closeApply();groupDialog=undefined;
  modalDialogs.setReturnFocus(selectorForElement(button));
  const id=button.dataset.editTask!,meta=draft!.taskMeta(id);
  taskDialog={mode:'edit',id,label:meta.label,hint:meta.hint};
  render();
 }));
 document.querySelectorAll<HTMLButtonElement>('button[data-remove-task]').forEach(button=>button.addEventListener('click',()=>{
  const id=button.dataset.removeTask!;
  const res=draft!.removeTaskType(id);
  if(res.ok){saved='';effortNote=undefined;openQueues.delete(`work.${id}`);render();}
 }));
 document.querySelector('#add-group')?.addEventListener('click',()=>{
  closePicker(false,false);closeApply();taskDialog=undefined;
  modalDialogs.setReturnFocus('#add-group');
  groupDialog={mode:'add',id:'',label:'',routing:'order',agent:'',model:'',effort:''};
  render();
 });
 document.querySelectorAll<HTMLButtonElement>('button[data-edit-group]').forEach(btn=>btn.addEventListener('click',()=>{
  closePicker(false,false);closeApply();taskDialog=undefined;
  modalDialogs.setReturnFocus(selectorForElement(btn));
  const id=btn.dataset.editGroup!,g=draft!.groups()[id]!;
  groupDialog={mode:'edit',id,label:g.label,routing:g.routing};
  render();
 }));
 document.querySelectorAll<HTMLButtonElement>('button[data-remove-group]').forEach(btn=>btn.addEventListener('click',()=>{
  const id=btn.dataset.removeGroup!;
  if(draft!.removeGroup(id).ok){saved='';effortNote=undefined;openGroups.delete(id);render();}
 }));
 document.querySelectorAll<HTMLButtonElement>('button[data-group-expand]').forEach(btn=>btn.addEventListener('click',()=>{
  const id=btn.dataset.groupExpand!;
  if(!openGroups.delete(id))openGroups.add(id);
  render();
 }));
 document.querySelectorAll<HTMLButtonElement>('button[data-group-member]').forEach(btn=>btn.addEventListener('click',()=>{
  const gid=btn.dataset.groupMember!,action=btn.dataset.action!,index=Number(btn.dataset.index);
  if(action==='add'){draft!.editGroupMembers(gid,{kind:'add',item:{agent:'',model:'',effort:''}});openGroups.add(gid);}
  else if(action==='toggle_off')draft!.editGroupMembers(gid,{kind:'toggle_off',index});
  else if(action==='remove')draft!.editGroupMembers(gid,{kind:'remove',index});
  else if(action==='up')draft!.editGroupMembers(gid,{kind:'move',index,to:index-1});
  else if(action==='down')draft!.editGroupMembers(gid,{kind:'move',index,to:index+1});
  saved='';effortNote=undefined;render();
 }));
 document.querySelectorAll<HTMLSelectElement>('select[data-bind-group]').forEach(sel=>sel.addEventListener('change',()=>{
  const taskId=sel.dataset.bindGroup!;
  draft!.bindTaskGroup(taskId,sel.value||null);
  saved='';effortNote=undefined;render();
 }));
 document.querySelectorAll<HTMLInputElement>('input[data-budget]').forEach(input=>input.addEventListener('input',()=>{
 draft!.setBudget(input.dataset.budget as BudgetKey,input.valueAsNumber);
 const changed=draft!.changes().length;
 document.querySelector<HTMLButtonElement>('#diff')!.disabled=!changed||!draft!.valid();
 document.querySelector<HTMLButtonElement>('#undo')!.disabled=!changed;
 document.querySelector<HTMLElement>('.footer-status')!.textContent=changed+' '+copy.项修改待确认;
 }));
 document.querySelector('#diagnostic')!.addEventListener('click',()=>{diagnosing=true;render();});
 document.querySelector('#help')!.addEventListener('click',()=>{help=!help;render();});
 document.querySelector('#btn-back-board')!.addEventListener('click',backToBoard);
 document.querySelector('#copy-guide')?.addEventListener('click',async()=>{
 const text=document.querySelector<HTMLTextAreaElement>('#guide-instruction')!;
 const status=document.querySelector<HTMLElement>('#copy-status')!;
 try {await navigator.clipboard.writeText(text.value);status.textContent=copy.已复制粘贴给AI助手即可;}
 catch {text.focus();text.select();status.textContent=copy.已选中请按C复制;}
 });
 for(const id of ['reload','guide-reload'])document.querySelector('#'+id)?.addEventListener('click',reload);
 document.querySelector('#sync')?.addEventListener('click',syncModels);
 document.querySelector('#refresh')?.addEventListener('click',probe);
 document.querySelectorAll<HTMLButtonElement>('button[data-queue]').forEach(button=>button.addEventListener('click',()=>{
 const path=button.dataset.queue!;
 if(!openQueues.delete(path))openQueues.add(path);
 render();
 document.querySelector<HTMLButtonElement>(`button[data-queue="${path}"]`)?.focus();
 }));
 document.querySelectorAll<HTMLButtonElement>('button[data-focus]').forEach(button=>button.addEventListener('click',()=>{
 const target=document.querySelector<HTMLButtonElement|HTMLSelectElement>(`[data-path="${button.dataset.focus}"][data-field="${button.dataset.field}"]`);
 if(target&&!target.disabled){target.focus();if(target.tagName==='BUTTON')target.click();else try{(target as HTMLSelectElement).showPicker();}catch{}}
 }));
 document.querySelector('#undo')?.addEventListener('click',()=>{saved='';effortNote=undefined;taskDialog=undefined;groupDialog=undefined;draft!.undo();editor?.back();message=copy.修改已撤销已恢复读取时的设置;render();});
 document.querySelector('#diff')?.addEventListener('click',()=>{closePicker(false,false);closeApply();taskDialog=undefined;groupDialog=undefined;modalDialogs.setReturnFocus('#diff');editor?.preview();render();});
 document.querySelector('#recover')?.addEventListener('click',recover);
 document.querySelectorAll<HTMLButtonElement>('button[data-review],button[data-work]').forEach(button=>{
  if(locked||reading||(button.dataset.action==='add'&&!draft?.canEdit().addToQueue)){button.disabled=true;return;}
  button.addEventListener('click',()=>{
   saved='';effortNote=undefined;
   const path=button.dataset.review||`work.${button.dataset.work!}`,index=Number(button.dataset.index),action=button.dataset.action;
   draft!.editQueue(path,action==='add'?{kind:'add',item:{agent:'',model:'',effort:''}}:action==='remove'?{kind:'remove',index}:action==='promote'?{kind:'promote',index}:{kind:'move',index,to:index+(action==='up'?-1:1)});
   render();
  });
 });
 document.querySelectorAll<HTMLButtonElement>('button[data-path][data-field="model"]').forEach(button=>{
 button.disabled=!!locked||reading;
 const open=()=>{closeApply();closePicker();if(applyNotice){applyNotice=undefined;render();}picker={path:button.dataset.path!,query:''};renderPicker();};
  button.addEventListener('click',open);
  button.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();open();}});
 });
 document.querySelectorAll<HTMLButtonElement>('button[data-apply-from]').forEach(button=>{
 button.disabled=!!locked||reading;
 button.addEventListener('click',()=>{
 closePicker();closeApply();if(applyNotice){applyNotice=undefined;render();}
 const from=button.dataset.applyFrom!;
 const reason=draft!.applyBlocked(from);
 if(reason){showApplyRefusal(from,reason);return;}
 applying={from,selected:new Set(draft!.applyTargets(from).filter(t=>!t.same).map(t=>t.path))};
 renderApply(true);
 });
 button.addEventListener('keydown',event=>{if(event.key==='Escape'&&applying){event.preventDefault();closeApply(true);}else if(event.key==='Enter'||event.key===' '){event.preventDefault();button.click();}});
 });
 renderApply();
 renderPicker();
 const checking=draft?.check.kind==='checking';
 if(locked||checking||reading)document.querySelectorAll<HTMLButtonElement>('button[data-group-member]').forEach(el=>el.disabled=true);
 if(locked||reading||!draft?.canEdit().select)document.querySelectorAll<HTMLSelectElement>('select[data-path]').forEach(el=>el.disabled=true);
 if(locked||checking||reading){for(const id of ['sync','refresh','undo','diff','reload']){const el=document.querySelector<HTMLButtonElement>('#'+id);if(el)el.disabled=true;}}
 document.querySelectorAll<HTMLSelectElement>('select[data-path]').forEach(select=>select.addEventListener('change',()=>{saved='';effortNote=draft!.select(select.dataset.path!,select.dataset.field as keyof ModelTriple,select.value);render();}));
 restoreFocusSnapshot(app,focusSnap);
 const modalSpec=taskDialogSpec(locked)??groupDialogSpec(locked)??diffDialogSpec(reviewing,syncPreview);
 const shouldRestore=restoreModalFocus;
 restoreModalFocus=false;
 modalDialogs.sync(modalSpec,{restoreFocus:shouldRestore});
}
function showApplyRefusal(from:string,reason:ApplyRefusal) {
 applyNotice={from,reason};render();
}
function closeApply(restoreFocus=false) {
 const from=applying?.from;
 applying=undefined;document.querySelector('.apply-popup')?.remove();
 const button=document.querySelector<HTMLButtonElement>(`button[data-apply-from="${from}"]`);
 button?.setAttribute('aria-expanded','false');button?.removeAttribute('aria-controls');
 if(restoreFocus)button?.focus();
}
function renderApply(focus=false) {
 const active=document.activeElement as HTMLElement|null;
 const focused=active?.closest('.apply-popup')?(active.dataset.applyTarget||active.id):undefined;
 document.querySelector('.apply-popup')?.remove();
 if(!applying||!draft)return;
 if(editor?.state.kind!=='draft'){closeApply();return;}
 const {from,selected}=applying,source=cell(draft.config,from);
 const popup=document.createElement('div');popup.className='popup apply-popup';popup.id='apply-targets';popup.setAttribute('role','dialog');popup.setAttribute('aria-label',copy.复制到其他工作);
 popup.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();closeApply(true);}else if(event.key==='Tab'){trapTabKey(popup,event);}});
 popup.innerHTML=`<div class="apply-targets">${draft.applyTargets(from).map(t=>`<label><input type="checkbox" data-apply-target="${t.path}" ${selected.has(t.path)?'checked':''}><span>${escape(applyTargetText({name:pathLabel(t.path),now:summary(cell(draft!.config,t.path)),next:summary(source),same:t.same}))}</span></label>`).join('')}</div><div class="apply-actions"><button id="cancel-apply">${copy.取消}</button><button class="primary" id="apply-primary" ${selected.size?'':'disabled'}>${copy.应用}</button></div>`;
 popup.querySelectorAll<HTMLInputElement>('input').forEach(input=>input.addEventListener('change',()=>{
 if(input.checked)selected.add(input.dataset.applyTarget!);else selected.delete(input.dataset.applyTarget!);
 popup.querySelector<HTMLButtonElement>('#apply-primary')!.disabled=!selected.size;
 }));
 popup.querySelector('#cancel-apply')!.addEventListener('click',()=>closeApply(true));
 popup.querySelector('#apply-primary')!.addEventListener('click',()=>{
 effortNote=undefined;
 const result=draft!.applyPrimary(from,[...selected]);
 closeApply();
 if(result.kind==='applied'){applyNotice=undefined;saved='';render();document.querySelector<HTMLButtonElement>(`button[data-apply-from="${from}"]`)?.focus();}
 else showApplyRefusal(from,result.reason);
 });
 document.body.append(popup);
 const button=document.querySelector<HTMLElement>(`button[data-apply-from="${from}"]`)!;
 button.setAttribute('aria-expanded','true');button.setAttribute('aria-controls','apply-targets');
 positionPopup(popup,button);
 if(focus)popup.querySelector<HTMLInputElement>('input')?.focus();
 else if(focused)popup.querySelector<HTMLElement>(`[data-apply-target="${focused}"],#${focused.replaceAll('.','\\.')}`)?.focus();
}
function closePicker(update=false,restoreFocus=true) {
 const path=picker?.path;picker=undefined;
 document.querySelector('.model-popup')?.remove();
 if(update)render();
 const button=document.querySelector<HTMLButtonElement>(`button[data-path="${path}"][data-field="model"]`);
 button?.setAttribute('aria-expanded','false');
 if(restoreFocus)button?.focus();
}
function renderPicker() {
 if(editor&&editor.state.kind!=='draft'){closePicker(false,false);return;}
 if(!picker||!draft){document.querySelector('.model-popup')?.remove();return;}
 const {path,query,source}=picker,c=cell(draft.config,path);
 const button=document.querySelector<HTMLButtonElement>(`button[data-path="${path}"][data-field="model"]`);
 if(!button){closePicker();return;}
 const check=draft.check,evidence=draft.evidence;
 const unavailable=pickerUnavailable(check,c.agent,reading);
 const view=pickerView({models:evidence?.capabilities[c.agent]?.models||{},current:c.model,query,source,unavailable});
 const items=view.groups.flatMap(g=>g.items);
 if(!reading&&check.kind==='checked')picker.active=items.find(i=>i.id===picker!.active&&!i.disabled)?.id||(picker.active?undefined:items.find(i=>i.selected&&!i.disabled)?.id)||items.find(i=>!i.disabled)?.id;
 const search=(input:HTMLInputElement)=>{picker!.query=input.value;picker!.active=undefined;renderPicker();};
 let popup=document.querySelector<HTMLDivElement>('.model-popup');
 if(!popup){
  popup=document.createElement('div');popup.className='popup model-popup';
  popup.innerHTML=`<div class="picker-content"><label class="picker-search"><span>${copy.搜索模型}</span><input role="combobox" aria-expanded="true" aria-autocomplete="list" aria-controls="picker-results" aria-describedby="picker-shortcuts" aria-label="${copy.搜索模型}" placeholder="${copy.搜索模型示例}" value="${escape(query)}"></label><div class="picker-body"></div></div><div class="popup-note"><div id="picker-shortcuts">${copy.来源切换快捷键}</div><div role="status" aria-live="polite" aria-atomic="true"></div></div>`;
  popup.addEventListener('click',event=>event.stopPropagation());
  popup.querySelector('input')!.addEventListener('compositionend',event=>search(event.target as HTMLInputElement));
  document.body.append(popup);
 }
 popup.querySelector('.picker-body')!.innerHTML=`<div class="provider-tabs">${view.sources.map(s=>`<button data-source="${escape(s.id)}" class="${!query.trim()&&view.groups.some(g=>g.source===s.id)?'active':''}"><span>${escape(s.label)}</span><span>${s.count}</span></button>`).join('')}</div><div class="option-list" id="picker-results" role="listbox" aria-label="${copy.可选模型}">${view.groups.map(g=>`<div role="group" aria-label="${escape(g.label)}"><div class="option-group">${escape(g.label)}</div>${g.items.map(i=>`<button id="picker-option-${items.indexOf(i)}" role="option" tabindex="-1" aria-selected="${i.selected}" aria-disabled="${!!i.disabled}" class="option${i.selected?' selected':''}" data-model="${escape(i.id)}" ${i.disabled?'disabled':''}><span class="option-info"><span>${escape(i.label)}</span><span class="sub">${escape(i.disabled||pickerEfforts(i.efforts))}</span></span>${i.selected?`<span class="check">${copy.选中标记}</span>`:''}</button>`).join('')}</div>`).join('')}${view.empty?`<p class="empty">${escape(view.empty)}</p>`:''}</div>`;
 popup.querySelector('[aria-live]')!.textContent=pickerCount(items.filter(i=>!i.disabled).length);
 button.setAttribute('aria-expanded','true');
 positionPicker();
 const input=popup.querySelector<HTMLInputElement>('input')!;
 const highlight=()=>{
  popup!.querySelectorAll<HTMLElement>('[data-model]').forEach(option=>option.classList.toggle('active',option.dataset.model===picker?.active));
  const active=Array.from(popup!.querySelectorAll<HTMLElement>('[data-model]')).find(option=>option.dataset.model===picker?.active);
  if(active){input.setAttribute('aria-activedescendant',active.id);active.scrollIntoView?.({block:'nearest'});}
  else input.removeAttribute('aria-activedescendant');
 };
 input.onkeydown=event=>{
  if(event.isComposing||event.keyCode===229)return;
  if(event.altKey&&(event.key==='ArrowLeft'||event.key==='ArrowRight')){
   event.preventDefault();
   const index=view.sources.findIndex(s=>s.id===view.groups.find(g=>g.source!=='current')?.source);
   const next=view.sources[Math.max(0,Math.min(view.sources.length-1,index+(event.key==='ArrowRight'?1:-1)))];
   if(next){picker!.source=next.id;picker!.query='';picker!.active=undefined;input.value='';renderPicker();}
   return;
  }
  if(event.key==='Escape'||event.key==='Tab'){event.preventDefault();closePicker();}
  else if(event.key==='ArrowUp'||event.key==='ArrowDown'||event.key==='Home'||event.key==='End'){
   event.preventDefault();picker!.active=moveActive(view,picker!.active,event.key);highlight();
  }else if(event.key==='Enter'){
   event.preventDefault();
   Array.from(popup!.querySelectorAll<HTMLButtonElement>('[data-model]')).find(b=>b.dataset.model===picker?.active&&!b.disabled)?.click();
  }
 };
 input.oninput=event=>{if(!event.isComposing)search(input);};
 popup.querySelectorAll<HTMLButtonElement>('[data-source]').forEach(b=>b.addEventListener('click',()=>{picker!.source=b.dataset.source;picker!.active=undefined;renderPicker();}));
 popup.querySelectorAll<HTMLButtonElement>('[data-model]').forEach(b=>b.addEventListener('click',()=>{saved='';effortNote=draft!.select(path,'model',b.dataset.model!);closePicker(true);}));
 if(document.activeElement!==input)input.focus();
 highlight();
}
function positionPicker() {
 const popup=document.querySelector<HTMLDivElement>('.model-popup');
 const button=document.querySelector<HTMLButtonElement>(`button[data-path="${picker?.path}"][data-field="model"]`);
 if(!popup||!button)return;
 positionPopup(popup,button);
}
function positionPopup(popup:HTMLElement,button:HTMLElement) {
 const rect=button.getBoundingClientRect();
 popup.style.maxHeight=Math.max(0,window.innerHeight-20)+'px';
 const above=rect.bottom+4+popup.offsetHeight>window.innerHeight-10;
 const space=above?rect.top-14:window.innerHeight-rect.bottom-14;
 popup.style.maxHeight=Math.max(0,space)+'px';
 popup.style.left=Math.max(10,Math.min(rect.left,window.innerWidth-popup.offsetWidth-10))+'px';
 popup.style.top=Math.max(10,above?rect.top-popup.offsetHeight-4:rect.bottom+4)+'px';
}
function positionPopups() {
 positionPicker();
 const popup=document.querySelector<HTMLElement>('.apply-popup');
 const button=document.querySelector<HTMLElement>(`button[data-apply-from="${applying?.from}"]`);
 if(popup&&button)positionPopup(popup,button);
}
window.addEventListener('resize',positionPopups);
window.addEventListener('scroll',event=>{
 if(!(event.target as Element)?.closest?.('.popup'))positionPopups();
},true);
document.addEventListener('click',event=>{
 const target=event.target as Element;
 if(applying&&!target.closest('.apply-popup,button[data-apply-from],#refresh,#reload'))closeApply();
 if(picker&&!target.closest('.model-popup,button[data-path][data-field="model"],button[data-focus],#refresh,#reload'))closePicker();
});
function reload() {
 if(reading)return;
 if(draft?.changes().length){message=copy.修改还在若要重新读取设置请先撤销修改;render();}else void read();
}
function disableReload(disabled:boolean) {
 for(const id of ['reload','guide-reload']){
  const button=document.querySelector<HTMLButtonElement>('#'+id);if(button)button.disabled=disabled;
 }
}
async function read(automatic=false) {
 const previous=guideInput&&appInfoLoaded?guide(guideInput,appInfo):undefined;
 reading=true; saved='';effortNote=undefined;taskDialog=undefined;groupDialog=undefined;
 // 自动读取保留卡片 DOM，复制提示、焦点和文字选区不受影响。
 if(automatic)disableReload(true);
 else {message=copy.正在读取本机设置;render();}
 try {snapshot=await mygo.call<Snapshot & {path?:string;validation?:{errors:string[]}}>('Host.ReadConfig');
 const result=snapshot as Snapshot & {path?:string;validation?:{errors:string[]}};
 guideInput=snapshot.file_state==='ready'?undefined:{fileState:result.file_state,path:result.path,config:result.config,errors:result.validation?.errors};editor=undefined;draft=snapshot.file_state==='ready'&&snapshot.config?(editor=new Editor(snapshot)).state.draft:undefined;message=snapshot.file_state==='ready'?loadedMessage:'';}
 catch {guideInput={hostUnavailable:true};snapshot=undefined;editor=undefined;draft=undefined;message=copy.读取环境无法使用请让AI助手检查已绑定的Python至少310及;}
 await appInfoReady;
 reading=false;
 const current=guideInput?guide(guideInput,appInfo):undefined;
 if(automatic&&previous&&current&&previous.kind===current.kind&&previous.detail===current.detail)disableReload(false);
 else render();
 if(draft)void probe();
}
function rereadOnFocus() {
 board.rereadOnFocus();
 if(shouldRereadOnFocus({ready:!!draft,reading}))void read(true);
}
window.addEventListener('focus',rereadOnFocus);
document.addEventListener('visibilitychange',()=>{
 if(document.visibilityState==='visible')rereadOnFocus();
});
// 与读取并行；无论成功或失败，来源落定后才展示引导卡与指令。
const appInfoReady=loadAppInfo(()=>mygo.call<AppInfo>('Host.AppInfo')).then(info=>{appInfo=info;appInfoLoaded=true;});
void board.load();
void read();

async function save(){
 if(!editor||draft?.check.kind==='checking'||reading)return;
 const method=editor.state.kind==='preview'&&editor.state.sync?'Host.ApplySync':'Host.Apply';
 const pending=editor.save((candidate,hash)=>mygo.call<Outcome>(method,candidate,hash));
 saved='';message=copy.正在保存请等待结果;render();
 const result=await pending;diagnostic=result;draft=editor.state.draft;snapshot=editor.state.base;
 saved=result?.status==='applied'?bannerText({kind:'saved'}):'';message=result?.status==='applied'?'':editor.state.kind==='preview'?copy.同步已拒绝:editor.state.kind==='uncertain'?copy.保存结果待确认请显式检查当前设置:editor.state.kind==='conflict'?copy.设置已在别处更新请读取最新设置并人工核对:copy.保存前检查未通过修改还在请点击重新核对或让AI助手检查环境再确认;render();
 if(result?.status==='applied')void probe();
}
async function recover(){
 if(!editor||reading)return;
 reading=true;saved='';render();let recovered=false;
 try{const latest=await mygo.call<Snapshot>('Host.ReadConfig');if(editor.recover(latest)){draft=editor.state.draft;snapshot=editor.state.base;recovered=true;message=('retained' in editor.state?copy.请参考上次修改重新选择并查看差异:copy.当前设置与待保存的设置一致);saved=bannerText({kind:'recovered'});}else message=copy.当前设置仍无法读取修改还在请让AI助手处理后再次检查;}
 catch{message=copy.检查失败修改还在请处理环境后再次检查;}
 reading=false;render(); if(recovered)void probe();
}
