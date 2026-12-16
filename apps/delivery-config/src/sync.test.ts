import {expect,test} from 'bun:test';
import {Window} from 'happy-dom';

const win=new Window(),doc=win.document;
const model={agent:'pi',model:'gpt-6.1',effort:'high'};
const config={version:11,dispatch:{parallel:4,max_turns:100},model_families:{},modes:{},
 groups:{pool:{label:'开发',routing:'order',members:[model],off:[]}},
 work:{custom:{label:'开发工作',hint:'',group:'pool'}},
 review:Object.fromEntries(['implementation','whole-change'].map(s=>[s,Object.fromEntries(['standards','spec'].map(a=>[a,{...model,candidates:[]}]))]))};
const next=structuredClone(config);
next.groups.pool.members[0]!.model='gpt-6.2';
let saved:any,preview=config,reject=true;
const evidence=(request_id:string)=>({request_id,observed_at:'now',gateway:{status:'ok'},
 sources:{pi:{status:'ok'}},capabilities:{pi:{binary:true,models:{'gpt-6.2':['high']}}}});
Object.assign(globalThis,{window:win,document:doc,navigator:win.navigator,mygo:{call:async(name:string,...args:any[])=>{
 if(name==='Host.AppInfo')return {config_path:'/tmp/sync.json'};
 if(name==='Host.ReadConfig')return {file_state:'ready',config,base_hash:'original',cells:{}};
 if(name==='Host.ProbeCapabilities')return evidence(args[0]);
 if(name==='Host.PreviewSync')return {evidence:evidence(args[1]),preview:{config:preview,unresolved:[]}};
 if(name==='Host.ApplySync'){saved=args;if(reject)return {status:'rejected',error:{code:'invalid_candidate'}};return {status:'applied',config:args[0],base_hash:'new',changed:true};}
 throw Error(name);
}}});
doc.body.innerHTML='<div id="app"></div>';
await import('./main?sync');
const click=async(s:string)=>{doc.querySelector<HTMLButtonElement>(s)!.click();await Bun.sleep(10);};
test('同步无变化不保存，组变更先预览，可撤销，确认后才提交基线',async()=>{
 await Bun.sleep(20);
 await click('#sync');
 expect(doc.querySelector('#save')).toBeNull();
 preview=next;
 await click('#sync');
 expect(doc.querySelector('.diff-panel')!.textContent).toContain('GPT 6.2');
 await click('#back');
 expect(doc.querySelector<HTMLButtonElement>('#diff')!.disabled).toBe(true);
 expect(saved).toBeUndefined();
 await click('#sync');
 await click('#save');
 expect(doc.querySelector('#save')).not.toBeNull();
 reject=false;saved=undefined;
 await click('#save');
 expect(saved).toEqual([next,'original']);
 expect(doc.querySelector('.group-binding-summary')!.textContent).toContain('GPT 6.2');
});
