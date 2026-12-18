import {pickerUnavailable} from './copy';
export type ModelTriple = {agent: string; model: string; effort: string};
export type Cell = ModelTriple & {fallbacks?:ModelTriple[]; candidates?:ModelTriple[]};
export const GROUP_ROUTINGS = ['order','rotate','different_family'] as const;
export type GroupRouting = typeof GROUP_ROUTINGS[number];
export type GroupMember = ModelTriple | {group:string};
export type ModelGroup = {label:string; routing:GroupRouting; members:GroupMember[]; off:number[]};
export type GroupValidationError = 'invalid_id'|'reserved_id'|'duplicate_id'|'empty_label'|'invalid_routing'|'empty_members'|'group_in_use'|'cycle';
export type GroupMemberEdit =
 | {kind:'add';item:GroupMember}
 | {kind:'set';index:number;item:GroupMember}
 | {kind:'move';index:number;to:number}
 | {kind:'remove';index:number}
 | {kind:'toggle_off';index:number};
export function isGroupRef(member:GroupMember):member is {group:string} {
 return typeof (member as {group?:unknown}).group==='string';
}
export const RESERVED_TASK_IDS = new Set(['review','map','all']);
export type TaskTypeMeta = {label:string; hint:string};
export type WorkCell = Cell & Partial<TaskTypeMeta> & {purpose?:string; group?:string; executor?:string};
export type TaskTypeValidationError = 'invalid_id'|'reserved_id'|'duplicate_id'|'empty_label'|'last_task_type'|'executor_in_use';
export type AddTaskTypeInput = {id:string; label:string; hint?:string; agent?:string; model?:string; effort?:string; fallbacks?:ModelTriple[]; group?:string};
export const DEFAULT_TASK_META: Record<string, TaskTypeMeta> = {
 planning: {label:'规划', hint:'拆需求、定方案'},
 design: {label:'设计', hint:'界面与交互'},
 frontend: {label:'前端开发', hint:'写页面代码'},
 backend: {label:'后端开发', hint:'写服务端代码'},
 testing: {label:'测试', hint:'写测试并验证'},
 coordinator: {label:'协调', hint:'当前协调会话的推荐观测值'},
 research: {label:'调研', hint:'独立调查与搜索'},
 prototype: {label:'原型', hint:'设计原型与交互探索'},
 integration: {label:'集成', hint:'逐票集成辅助'},
 assistance: {label:'协助', hint:'内部辅助检索与实现'},
 'second-opinion': {label:'第二意见', hint:'咨询子代理'},
};
export type FallbackEdit = {kind:"add";item:ModelTriple}|{kind:"set";index:number;item:ModelTriple}|{kind:"move";index:number;to:number}|{kind:"promote";index:number}|{kind:"remove";index:number};
export const budgetKeys = ["parallel", "max_turns"] as const;
export type BudgetKey = typeof budgetKeys[number];
export const defaultBudget = {parallel:4, max_turns:100};
export type Config = {dispatch?: Record<BudgetKey, number>;model_families?:Record<string,Record<string,{family:string;source:"user_declared"}>>;groups?:Record<string,ModelGroup>;work: Record<string, WorkCell>; review: Record<string, Record<string, Cell>>; modes: Record<string, unknown>; [key: string]: unknown};
export type SourceEvidence = {status:string;next_step:string;reason?:string;route?:'gateway'|'direct'|'official'|'cli'|'cache'|null};
export type Evidence = {request_id:string; observed_at:string; gateway:{status:string}; capabilities:Record<string,{binary:boolean;models:Record<string,string[]>}>; sources:Record<string,SourceEvidence>};
// 唯一的核对状态；网关是否可达只看证据里的 gateway.status，不从 sources 反推。
export type Check =
 | {kind:'idle'}
 | {kind:'checking'; request:string}
 | {kind:'checked'; evidence:Evidence}
 | {kind:'unreachable'; cause:'gateway'|'call_failed'};
// 唯一的项状态口径（R4）；页面只做映射。
export type ItemStatus =
 | {kind:'checking'} | {kind:'unverified'}
 | {kind:'ok'} | {kind:'incomplete'}
 | {kind:'tool_off'; reason:string}
 | {kind:'model_gone'} | {kind:'effort_gone'};
export type ApplyTarget = {path:string; same:boolean};
export type ApplyRefusal = {kind:'not_checked'} | {kind:'source';status:Exclude<ItemStatus,{kind:'ok'}>} | {kind:'no_target'};
export type ApplyResult = {kind:'applied';changed:string[]} | {kind:'refused';reason:ApplyRefusal};
export type CellStatus = {
 path:string;
 primary:ItemStatus;
 queue:ItemStatus[];
 queueLabel:'备用'|'候选';
 // 主选可用、或尚未核对（无法判断）时为 null。
 takeover:{kind:'fallback';index:number}|{kind:'none'}|{kind:'candidates';usable:number}|null;
};
export const agentIds = ['pi','codex','claude','antigravity'];
export const work = ['planning','design','frontend','backend','testing'];
export const reviewPaths = ['implementation','whole-change'].flatMap(s=>['standards','spec'].map(a=>`review.${s}.${a}`));
export const paths = [...work.map(n=>`work.${n}`), ...reviewPaths];
const TASK_ID_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
function isValidLabel(value:unknown):boolean {
 if(typeof value!=='string')return false;
 const trimmed=value.trim();
 return trimmed.length>0 && trimmed.toLowerCase()!=='unknown';
}
export function cell(config: Config, path:string):Cell {
 const p=path.split('.');
 if(p[0]==='group'){
  const m=config.groups?.[p[1]!]?.members[Number(p[3])];
  return (m && !isGroupRef(m)) ? m : {agent:'',model:'',effort:''};
 }
 const parent=p[0]==='work'?config.work[p[1]!]!:config.review[p[1]!]![p[2]!]!;
 const list=p[0]==='work'?'fallbacks':'candidates';const offset=p[0]==='work'?2:3;
 return p[offset]===list?parent[list]![Number(p[offset+1])]!:parent;
}
export type EffortChange = {path:string;from:string;to:string};
export const EFFORT_ORDER = ['none','minimal','low','medium','high','xhigh','max','ultra'] as const;
export function nearestEffort(current:string,supported:string[]):string {
 if(supported.includes(current))return current;
 const order:readonly string[]=EFFORT_ORDER,index=order.indexOf(current);
 if(index<0)return '';
 let nearest='',distance=Infinity;
 for(const [i,effort] of order.entries())if(supported.includes(effort)&&Math.abs(i-index)<distance){
 nearest=effort;distance=Math.abs(i-index);
 }
 return nearest;
}
export class Draft {
 config:Config;
 check:Check={kind:'idle'};
 constructor(readonly snapshot:Config) {this.config=structuredClone(snapshot);}
 get evidence():Evidence|undefined {return this.check.kind==='checked'?this.check.evidence:undefined;}
 workIds():string[] {return Object.keys(this.config.work);}
 groupIds():string[] {return Object.keys(this.config.groups??{});}
 groups(source:Config=this.config):Record<string,ModelGroup> {return source.groups??{};}
 isGroupBound(id:string, source:Config=this.config):boolean {
  const g=source.work[id]?.group;
  return typeof g==='string' && g.length>0;
 }
 allPaths():string[] {return [...this.workIds().map(id=>`work.${id}`),...reviewPaths];}
 groupReferrers(gid:string):string[] {
  const refs:string[]=[];
  for(const id of this.workIds())if(this.config.work[id]?.group===gid)refs.push(id);
  for(const [other,g] of Object.entries(this.groups())){
   if(other!==gid && g.members.some(m=>isGroupRef(m)&&m.group===gid))refs.push(other);
  }
  return refs;
 }
 canRemoveGroup(gid:string):{ok:true}|{ok:false;reason:'not_found'|'group_in_use';referrers?:string[]} {
  if(!Object.hasOwn(this.groups(),gid))return {ok:false,reason:'not_found'};
  const refs=this.groupReferrers(gid);
  if(refs.length)return {ok:false,reason:'group_in_use',referrers:refs};
  return {ok:true};
 }
 addGroup(input:{id:string;label:string;routing:GroupRouting;members:GroupMember[]}):{ok:true}|{ok:false;error:GroupValidationError} {
  if(typeof input.id!=='string'||!TASK_ID_RE.test(input.id))return {ok:false,error:'invalid_id'};
  if(RESERVED_TASK_IDS.has(input.id))return {ok:false,error:'reserved_id'};
  if(Object.hasOwn(this.groups(),input.id))return {ok:false,error:'duplicate_id'};
  if(!isValidLabel(input.label))return {ok:false,error:'empty_label'};
  if(!(GROUP_ROUTINGS as readonly string[]).includes(input.routing))return {ok:false,error:'invalid_routing'};
  if(!input.members.length)return {ok:false,error:'empty_members'};
  this.config.groups??={};
  this.config.groups[input.id]={
   label:input.label.trim(),
   routing:input.routing,
   members:structuredClone(input.members),
   off:[],
  };
  return {ok:true};
 }
 updateGroup(id:string, patch:{label?:string;routing?:GroupRouting}):{ok:true}|{ok:false;error:GroupValidationError} {
  const g=this.groups()[id];
  if(!g)return {ok:false,error:'invalid_id'};
  const label=patch.label!==undefined?patch.label:g.label;
  const routing=patch.routing!==undefined?patch.routing:g.routing;
  if(!isValidLabel(label))return {ok:false,error:'empty_label'};
  if(!(GROUP_ROUTINGS as readonly string[]).includes(routing))return {ok:false,error:'invalid_routing'};
  g.label=label.trim();
  g.routing=routing;
  return {ok:true};
 }
 removeGroup(id:string):{ok:true}|{ok:false;error:GroupValidationError} {
  const check=this.canRemoveGroup(id);
  if(!check.ok)return {ok:false,error:check.reason==='group_in_use'?'group_in_use':'invalid_id'};
  delete this.config.groups![id];
  return {ok:true};
 }
 editGroupMembers(id:string, edit:GroupMemberEdit) {
  const g=this.groups()[id];
  if(!g)return;
  if(edit.kind==='add'){g.members.push(structuredClone(edit.item));return;}
  if(edit.kind==='set'){g.members[edit.index]=structuredClone(edit.item);return;}
  if(edit.kind==='toggle_off'){
   const s=new Set(g.off);
   if(!s.delete(edit.index))s.add(edit.index);
   g.off=[...s].filter(i=>i>=0&&i<g.members.length).sort((a,b)=>a-b);
   return;
  }
  if(edit.kind==='remove'){
   if(g.members.length<=1)return;
   g.members.splice(edit.index,1);
   g.off=g.off.filter(i=>i!==edit.index).map(i=>i>edit.index?i-1:i);
   return;
  }
  if(edit.kind==='move'){
   if(edit.index<0||edit.index>=g.members.length||edit.to<0||edit.to>=g.members.length)return;
   const offFlags=g.members.map((_,i)=>g.off.includes(i));
   const [item]=g.members.splice(edit.index,1);
   const [flag]=offFlags.splice(edit.index,1);
   g.members.splice(edit.to,0,item!);
   offFlags.splice(edit.to,0,flag!);
   g.off=offFlags.flatMap((on,i)=>on?[i]:[]);
  }
 }
 bindTaskGroup(taskId:string, groupId:string|null):{ok:true}|{ok:false} {
  if(!Object.hasOwn(this.config.work,taskId))return {ok:false};
  const meta=this.taskMeta(taskId);
  if(groupId){
   if(!Object.hasOwn(this.groups(),groupId))return {ok:false};
   this.config.work[taskId]={agent:'',model:'',effort:'',group:groupId,label:meta.label,hint:meta.hint,...this.executorField(taskId)};
   return {ok:true};
  }
  const prevGroupId=this.config.work[taskId]?.group;
  const prevGroup=prevGroupId?this.groups()[prevGroupId]:undefined;
  const firstTriple=prevGroup?.members.find((m,i)=>!prevGroup.off.includes(i)&&!isGroupRef(m)) as ModelTriple|undefined;
  this.config.work[taskId]={
   agent:firstTriple?.agent??'',
   model:firstTriple?.model??'',
   effort:firstTriple?.effort??'',
   fallbacks:[],
   label:meta.label,
   hint:meta.hint,
   ...this.executorField(taskId),
  };
  return {ok:true};
 }
 executorField(id:string, source:Config=this.config):{executor?:string} {
  const target=source.work[id]?.executor;
  return typeof target==='string'?{executor:target}:{};
 }
 executorReferrers(id:string):string[] {
  return this.workIds().filter(other=>this.config.work[other]?.executor===id);
 }
 executorOptions(id:string):string[] {
  if(this.executorReferrers(id).length)return [];
  return this.workIds().filter(other=>other!==id&&!this.config.work[other]?.executor);
 }
 setTaskExecutor(id:string, target:string|null):{ok:true}|{ok:false} {
  const entry=this.config.work[id];
  if(!entry)return {ok:false};
  if(target===null){delete entry.executor;return {ok:true};}
  if(!this.executorOptions(id).includes(target))return {ok:false};
  entry.executor=target;
  return {ok:true};
 }
 taskMeta(id:string, source:Config=this.config):TaskTypeMeta {
  const entry=source.work[id];
  const fallback=DEFAULT_TASK_META[id];
  const label=typeof entry?.label==='string'&&entry.label.trim()?entry.label:fallback?.label??id;
  const hint=typeof entry?.hint==='string'?entry.hint:fallback?.hint??'';
  return {label,hint};
 }
 canRemoveTaskType(id:string):{ok:true}|{ok:false;reason:'last_task_type'|'not_found'|'executor_in_use'} {
  if(!Object.hasOwn(this.config.work,id))return {ok:false,reason:'not_found'};
  if(this.workIds().length<=1)return {ok:false,reason:'last_task_type'};
  if(this.executorReferrers(id).length)return {ok:false,reason:'executor_in_use'};
  return {ok:true};
 }
 addTaskType(input:AddTaskTypeInput):{ok:true}|{ok:false;error:TaskTypeValidationError} {
  if(typeof input.id!=='string'||!TASK_ID_RE.test(input.id))return {ok:false,error:'invalid_id'};
  if(RESERVED_TASK_IDS.has(input.id))return {ok:false,error:'reserved_id'};
  if(Object.hasOwn(this.config.work,input.id))return {ok:false,error:'duplicate_id'};
  if(!isValidLabel(input.label))return {ok:false,error:'empty_label'};
  this.config.work[input.id]={
   agent:input.agent??'',
   model:input.model??'',
   effort:input.effort??'',
   fallbacks:structuredClone(input.fallbacks??[]),
   label:input.label.trim(),
   hint:(input.hint??'').trim(),
  };
  return {ok:true};
 }
 updateTaskTypeMeta(id:string, patch:Partial<TaskTypeMeta>):{ok:true}|{ok:false;error:TaskTypeValidationError} {
  if(!Object.hasOwn(this.config.work,id))return {ok:false,error:'invalid_id'};
  const current=this.taskMeta(id);
  const label=patch.label!==undefined?patch.label:current.label;
  const hint=patch.hint!==undefined?patch.hint:current.hint;
  if(!isValidLabel(label))return {ok:false,error:'empty_label'};
  const entry=this.config.work[id]!;
  entry.label=label.trim();
  entry.hint=hint.trim();
  return {ok:true};
 }
 removeTaskType(id:string):{ok:true}|{ok:false;error:TaskTypeValidationError} {
  const res=this.canRemoveTaskType(id);
  if(!res.ok)return {ok:false,error:res.reason==='not_found'?'invalid_id':res.reason};
  delete this.config.work[id];
  return {ok:true};
 }
 applyTargets(from:string):ApplyTarget[] {
 const source=cell(this.config,from);
 return this.workIds().filter(id=>!this.isGroupBound(id)).map(id=>`work.${id}`).filter(p=>p!==from).map(path=>{
 const target=cell(this.config,path);
 return {path,same:source.agent===target.agent&&source.model===target.model&&source.effort===target.effort};
 });
 }
 applyBlocked(from:string):ApplyRefusal|undefined {
 if(!this.canEdit().select||this.check.kind!=='checked')return {kind:'not_checked'};
 const status=this.itemStatus(cell(this.config,from));
 if(status.kind!=='ok')return {kind:'source',status};
 }
 applyPrimary(from:string,to:string[]):ApplyResult {
 const reason=this.applyBlocked(from);
 if(reason)return {kind:'refused',reason};
 const source=cell(this.config,from);
 const targets=this.applyTargets(from).filter(t=>to.includes(t.path));
 if(!targets.length)return {kind:'refused',reason:{kind:'no_target'}};
 const changed=targets.filter(t=>!t.same).map(t=>t.path);
 for(const p of changed)for(const field of ['agent','model','effort'] as const)this.select(p,field,source[field]);
 return {kind:'applied',changed};
 }
 setBudget(key:BudgetKey, value:number) {
 this.config.dispatch={...(this.config.dispatch??defaultBudget),[key]:value};
 }
 private normalizedWork(id:string, source:Config) {
  const entry=source.work[id];
  if(!entry)return undefined;
  const meta=this.taskMeta(id,source);
  if(this.isGroupBound(id,source)){
   return {group:entry.group!,label:meta.label,hint:meta.hint,...this.executorField(id,source)};
  }
  return {
   agent:entry.agent,
   model:entry.model,
   effort:entry.effort,
   fallbacks:entry.fallbacks??[],
   label:meta.label,
   hint:meta.hint,
   ...this.executorField(id,source),
  };
 }
 changes() {
 const workIdSet=new Set([...Object.keys(this.snapshot.work),...Object.keys(this.config.work)]);
 const workChanges=[...workIdSet]
  .filter(id=>JSON.stringify(this.normalizedWork(id,this.snapshot))!==JSON.stringify(this.normalizedWork(id,this.config)))
  .map(id=>`work.${id}`);
 const groupIdSet=new Set([...Object.keys(this.snapshot.groups??{}),...Object.keys(this.config.groups??{})]);
 const groupChanges=[...groupIdSet]
  .filter(id=>JSON.stringify((this.snapshot.groups??{})[id])!==JSON.stringify((this.config.groups??{})[id]))
  .map(id=>`group.${id}`);
 const reviewChanges=reviewPaths.filter(p=>JSON.stringify(cell(this.snapshot,p))!==JSON.stringify(cell(this.config,p)));
 const budgets=budgetKeys.filter(key=>(this.snapshot.dispatch??defaultBudget)[key] !== (this.config.dispatch??defaultBudget)[key]);
 return [...workChanges,...groupChanges,...reviewChanges,...budgets.map(key=>'dispatch.'+key)];
 }
 candidate():Config {
 const result=structuredClone(this.config);
 if(typeof result.version==='number'&&result.version>=6&&result.version<=11){
  result.version=11;
  result.model_families??={};
  result.dispatch??={...defaultBudget};
  result.groups??={};
  for(const id of Object.keys(result.work)){
   const meta=this.taskMeta(id,result);
   const entry=result.work[id]!;
   if(this.isGroupBound(id,result)){
    result.work[id]={group:entry.group!,label:meta.label,hint:meta.hint,...this.executorField(id,result)} as unknown as WorkCell;
   } else {
    entry.label=meta.label;
    entry.hint=meta.hint;
    delete entry.purpose;
    delete entry.group;
    entry.fallbacks??=[];
   }
  }
 }
 return result;
 }
 editQueue(path:string,edit:FallbackEdit) {
  const parent=cell(this.config,path);
  const key=path.startsWith('review.')?'candidates':'fallbacks';
  const items=(parent[key]??=[]);
  if(edit.kind==='add')items.push(structuredClone(edit.item));
  else if(edit.kind==='set')items[edit.index]=structuredClone(edit.item);
  else if(edit.kind==='remove')items.splice(edit.index,1);
  else if(edit.kind==='promote'||(edit.kind==='move'&&edit.to<0)) {
   if(edit.index<0||edit.index>=items.length)return;
   const prev:ModelTriple={agent:parent.agent,model:parent.model,effort:parent.effort};
   const [picked]=items.splice(edit.index,1);
   if(!picked)return;
   parent.agent=picked.agent;parent.model=picked.model;parent.effort=picked.effort;
   items.unshift(prev);
  } else {
   items.splice(edit.to,0,items.splice(edit.index,1)[0]!);
  }
 }
 editCandidates(path:string,edit:FallbackEdit) {
  this.editQueue(path,edit);
 }
 editFallbacks(name:string,edit:FallbackEdit) {
  this.editQueue(`work.${name}`,edit);
 }
 // 核对只改 check，不碰 config（R1、R3）。只有最新请求的结果生效（R2）。
 beginProbe(id:string) {this.check={kind:'checking',request:id};}
 acceptProbe(value:Evidence) {
 if(this.check.kind!=='checking'||this.check.request!==value.request_id)return false;
 this.check=value.gateway?.status==='ok'?{kind:'checked',evidence:value}:{kind:'unreachable',cause:'gateway'};
 return true;
 }
 failProbe(id:string) {if(this.check.kind==='checking'&&this.check.request===id)this.check={kind:'unreachable',cause:'call_failed'};}
 private itemStatus(c:ModelTriple):ItemStatus {
 const check=this.check;
 if(check.kind==='checking')return {kind:'checking'};
 if(check.kind!=='checked')return {kind:'unverified'};
 if(!c.agent||!c.model||!c.effort)return {kind:'incomplete'};
 const source=check.evidence.sources[c.agent];
 if(source?.status!=='ok')return {kind:'tool_off',reason:source?.reason||source?.next_step||'没有该工具的核对结果'};
 const levels=check.evidence.capabilities[c.agent]?.models[c.model];
 if(!levels)return {kind:'model_gone'};
 return levels.includes(c.effort)?{kind:'ok'}:{kind:'effort_gone'};
 }
 status(path:string):CellStatus {
 if(path.startsWith('work.')&&this.isGroupBound(path.slice(5))){
  const gid=this.config.work[path.slice(5)]!.group!;
  const g=this.groups()[gid];
  const hasActive=Boolean(g && g.members.some((_,i)=>!g.off.includes(i)));
  return {path,primary:hasActive?{kind:'ok'}:{kind:'incomplete'},queue:[],queueLabel:'备用',takeover:null};
 }
 if(path.startsWith('group.')){
  const c=cell(this.config,path);
  return {path,primary:this.itemStatus(c),queue:[],queueLabel:'备用',takeover:null};
 }
 const c=cell(this.config,path),isWork=path.startsWith('work.');
 const primary=this.itemStatus(c),queue=(isWork?c.fallbacks:c.candidates)?.map(i=>this.itemStatus(i))||[];
 let takeover:CellStatus['takeover']=null;
 if(this.check.kind==='checked'&&primary.kind!=='ok') {
 const first=queue.findIndex(q=>q.kind==='ok');
 takeover=isWork?(first>=0?{kind:'fallback',index:first}:{kind:'none'}):{kind:'candidates',usable:queue.filter(q=>q.kind==='ok').length};
 }
 return {path,primary,queue,queueLabel:isWork?'备用':'候选',takeover};
 }
 attention() {return this.check.kind!=='checked'?0:this.allPaths().filter(p=>{const s=this.status(p);return [s.primary,...s.queue].some(i=>i.kind!=='ok');}).length;}
 agentChoices() {
 const check=this.check;
 return agentIds.map(agent=>{
 if(check.kind!=='checked')return {agent,enabled:false};
 const source=check.evidence.sources[agent];
 return source?.status==='ok'?{agent,enabled:true}:{agent,enabled:false,reason:source?.reason||source?.next_step||'没有该工具的核对结果'};
 });
 }
 // 删除与调序始终允许（R7）；选择与新增只在已核对时开放。
 canEdit() {const on=pickerUnavailable(this.check)===undefined;return {select:on,addToQueue:this.check.kind==='checked'};}
 options(c:Cell) {return this.evidence?.sources[c.agent]?.status==='ok'?this.evidence.capabilities[c.agent]?.models[c.model] || []:[];}
 select(path:string, field:keyof ModelTriple,value:string):EffortChange|undefined {
 const c=cell(this.config,path); if(c[field]===value)return;
 c[field]=value;
 if(field==='agent') {c.model='';c.effort='';}
 if(field==='model' && !this.options(c).includes(c.effort)){
 const from=c.effort;c.effort=nearestEffort(from,this.options(c));
 if(c.effort&&c.effort!==from)return {path,from,to:c.effort};
 }
 }
 valid() {
 if(this.workIds().length<1)return false;
 const key=(c:ModelTriple)=>JSON.stringify([c.agent,c.model,c.effort]);
 return this.changes().every(p=>{
 if(p.startsWith("dispatch.")){const value=this.config.dispatch![p.slice(9) as BudgetKey];return Number.isSafeInteger(value)&&value>0;}
 if(p.startsWith("group.")){
  const gid=p.slice(6);
  const current=this.groups()[gid];
  if(!current)return true;
  if(!isValidLabel(current.label)||!(GROUP_ROUTINGS as readonly string[]).includes(current.routing)||!current.members.length)return false;
  const old=(this.snapshot.groups??{})[gid];
  const remaining=new Map<string,number>();
  for(const item of old?.members??[]){
   if(!isGroupRef(item))remaining.set(key(item),(remaining.get(key(item))||0)+1);
  }
  const consume=(item:ModelTriple)=>{const k=key(item),n=remaining.get(k)||0;if(n){remaining.set(k,n-1);return true;}return false;};
  return current.members.every(item=>{
   if(isGroupRef(item))return Object.hasOwn(this.groups(),item.group);
   return consume(item)||(this.check.kind==='checked'&&this.options(item).includes(item.effort));
  });
 }
 if(p.startsWith("work.")){
  const id=p.slice(5);
  const current=this.config.work[id];
  const old=this.snapshot.work[id];
  // 删除任务类型不需要新能力证据
  if(!current)return true;
  const meta=this.taskMeta(id);
  if(!isValidLabel(meta.label))return false;
  // 绑定模型组：目标组存在即可，无需重复核对三元组
  if(this.isGroupBound(id))return Object.hasOwn(this.groups(),current.group!);
  // 新增任务类型：主三元组及所有备用都必须在本次能力证据内
  if(!old||this.isGroupBound(id,this.snapshot)){
   if(this.check.kind!=='checked')return false;
   if(!this.options(current).includes(current.effort))return false;
   return (current.fallbacks||[]).every(item=>this.options(item).includes(item.effort));
  }
  const remaining=new Map<string,number>();
  for(const item of [old,...(old.fallbacks||[])])remaining.set(key(item),(remaining.get(key(item))||0)+1);
  const consume=(item:ModelTriple)=>{const k=key(item),n=remaining.get(k)||0;if(n){remaining.set(k,n-1);return true;}return false;};
  if(key(current)!==key(old)){
   const reused=consume(current);
   if(this.check.kind==='checked'){if(!this.options(current).includes(current.effort))return false;}
   else if(!reused)return false;
  } else {
   consume(current);
  }
  return (current.fallbacks||[]).every(item=>consume(item)||this.options(item).includes(item.effort));
 }
 const c=cell(this.config,p),old=cell(this.snapshot,p);
 const list="candidates";
 const remaining=new Map<string,number>();
 for(const item of [old,...(old[list]||[])])remaining.set(key(item),(remaining.get(key(item))||0)+1);
 const consume=(item:ModelTriple)=>{const k=key(item),n=remaining.get(k)||0;if(n){remaining.set(k,n-1);return true;}return false;};
 if(key(c)!==key(old)){
 const reused=consume(c);
 if(this.check.kind==='checked'){if(!this.options(c).includes(c.effort))return false;}
 else if(!reused)return false;
 } else {
 consume(c);
 }
 return (c[list]||[]).every(item=>consume(item)||this.options(item).includes(item.effort));
 });
 }
 undo() {this.config=structuredClone(this.snapshot);}
}
// 页面收到 Host 证据后的唯一收口：证据被拒绝（request 不匹配）而 draft 仍停在本次请求的 checking 时，
// 按核对失败处理，避免重新核对/重新读取永久禁用。旧请求的 id 不会命中 failProbe，仍被忽略（R2）。
export function settleProbe(draft:Draft,id:string,value:Evidence):boolean {
 if(draft.acceptProbe(value))return true;
 draft.failProbe(id);
 return false;
}
