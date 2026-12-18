import type {Evidence,Check,SourceEvidence} from './draft';
// 用户文字的唯一入口；运行数据与原始诊断原因不改写。
export const FORBIDDEN = ['Unknown','证据','元数据','未联网','草稿','原值','slug','probe'] as const;
export const copy = {
 取消同步:'取消同步',
 同步已拒绝:'同步未保存。请取消同步后重新获取最新模型，再核对差异。',
 同步最新模型:'同步最新模型',
 同步无变化:'核对完成，没有可自动更新的模型。',
 同步未解决:'项无法确认可用的同系列替换，已保留当前设置。',
 同步失败:'无法生成同步预览，请重新核对本机模型。',
 同步前处理修改:'请先保存或撤销当前修改，再同步模型。',
 同步需迁移:'请让初始化助手先将配置迁移到第 11 版。',
 高级模型组:'高级设置 · 模型组',
 "执行预算":"执行预算",
 "并发任务上限":"并发任务上限",
 "单次轮数上限":"单次轮数上限",
 "预算生效说明":"保存后对新任务生效",
 "核对完成后显示":"核对完成后显示",
 "按当前设置推算":"按当前设置推算；实际执行可能因备用接替而不同。",
 "复制到其他工作":"复制到其他工作",
 "应用":"应用",
 "取消":"取消",
 "可选模型":"可选模型",
 "搜索模型": "搜索模型",
 "搜索模型示例": "模型名或来源，如 sol 骏伯",
 "没有匹配的模型": "没有匹配的模型",
 "当前模型": "当前模型",
 "支持的思考程度": "支持的思考程度",
 "测试配置": "测试配置 · ",
 "本机设置": "本机设置 · ",
 "构建号未知": "构建号未知",
  "来源切换快捷键": "Alt + ← / → 切换来源；Tab 关闭",
  "选中标记": "✓",
  "检查": "检查",
  "每张票写完后": "每张票写完后",
  "合并前看整体": "合并前看整体",
  "写法是否合规": "写法是否合规",
  "是否做到Spec的要求": "是否做到 Spec 的要求",
  "正在读取本机设置": "正在读取本机设置…",
  "规划": "规划",
  "设计": "设计",
  "前端开发": "前端开发",
  "后端开发": "后端开发",
  "测试": "测试",
  "协调": "协调",
  "调研": "调研",
  "原型": "原型",
  "集成": "集成",
  "协助": "协助",
  "第二意见": "第二意见",
  "拆需求定方案": "拆需求、定方案",
  "界面与交互": "界面与交互",
  "写页面代码": "写页面代码",
  "写服务端代码": "写服务端代码",
  "写测试并验证": "写测试并验证",
  "已配置工具": "已配置工具",
  "运行工具": "运行工具",
  "模型": "模型",
  "思考程度": "思考程度",
  "请选择": "请选择",
  "还没选完整": "还没选完整",
  "去选择": "去选择",
  "这个运行工具": "这个运行工具",
  "换用其他工具": "换用其他工具",
  "这个模型已不在可用清单里": "这个模型已不在可用清单里",
  "换一个模型": "换一个模型",
  "这个模型不支持当前思考程度": "这个模型不支持当前思考程度",
  "换思考程度": "换思考程度",
  "主模型启动失败后会按顺序改用备用目前第一个可用的是备用": "主模型启动失败后会按顺序改用备用；目前第一个可用的是备用",
  "没有可用备用新任务会启动失败": "没有可用备用，新任务会启动失败。",
  "候选中": "候选中",
  "个可用": "个可用。",
  "项需处理": "项需处理",
  "备用": "备用",
  "实施结果": "实施结果",
  "整体交付": "整体交付",
  "代码规范": "代码规范",
  "需求符合度": "需求符合度",
  "请选择思考程度": "请选择思考程度",
  "候选": "候选：",
  "空": "空",
  "备用2": "备用：",
  "候选2": "候选",
  "上移": "上移",
  "下移": "下移",
  "设为主用": "设为主用",
  "上移为主模型": "上移为主模型",
  "上移一位": "上移一位",
  "下移一位": "下移一位",
  "设为工作主用提示": "将此备用切换为主模型，当前主模型移至备用 1",
  "设为检查主用提示": "将此候选切换为主模型，当前主模型移至候选 1",
  "备用顺位提示": "主模型不可用时按顺序接替，点“设为主用”可随时切换",
  "候选顺位提示": "按顺位选用检查模型，点“设为主用”可随时切换",
  "删除": "删除",
  "title核对完成后才能新增": "title=\"核对完成后才能新增\"",
  "添加候选": "添加候选",
  "配置处理引导": "配置处理引导",
  "影响": "影响",
  "下一步": "下一步",
  "给AI助手的指令": "给 AI 助手的指令",
  "复制指令": "复制指令",
  "重新读取": "重新读取",
  "独立诊断": "独立诊断",
  "核对结果": "核对结果",
  "此页包含配置工具的机器结果不会修改配置": "此页包含配置工具的机器结果。不会修改配置。",
  "返回设置": "返回设置",
  "设置模型设置": "设置 › 模型设置",
  "使用说明": "使用说明",
  "打开诊断": "打开诊断",
  "模型设置": "模型设置",
  "调整每种工作使用的AI核对差异后保存": "调整每种工作使用的 AI，核对差异后保存。",
  "每行是一种工作依次显示运行工具模型和思考程度": "每行是一种工作，依次显示运行工具、模型和思考程度。",
  "点模型格搜索或按来源选择备用会在主模型启动失败时依次接替": "点模型格搜索或按来源选择；备用会在主模型启动失败时依次接替。",
  "改好后点击查看差异确认后保存新任务会使用新设置指定预设的任务和正": "改好后点击“查看差异”，确认后保存；新任务会使用新设置，指定预设的任务和正在进行的任务保持原设置。",
  "遇到问题先按页面提示处理也可点击重新核对或打开诊断把结果交给AI": "遇到问题先按页面提示处理，也可点击“重新核对”或“打开诊断”，把结果交给 AI 助手。",
  "项设置需要处理其余": "项设置需要处理，其余",
  "项可以正常使用": "项可以正常使用。",
  "请人工核对后重新选择": "请人工核对后重新选择",
  "当前页面以最新设置为起点上次修改仅供参考请逐项重新选择再查看差异": "当前页面以最新设置为起点，上次修改仅供参考。请逐项重新选择，再查看差异。",
  "上次修改": "上次修改",
  "最新": "最新",
  "设置已在别处更新": "设置已在别处更新",
  "保存结果待确认": "保存结果待确认",
  "修改还在请检查当前设置并人工核对不会自动重试或回滚": "修改还在。请检查当前设置并人工核对，不会自动重试或回滚。",
  "读取最新设置并核对": "读取最新设置并核对",
  "检查当前保存结果": "检查当前保存结果",
  "工作模型": "工作模型",
  "每种工作的当前设置": "每种工作的当前设置",
  "工作": "工作",
  "添加备用": "添加备用",
  "结果检查": "结果检查",
  "分别检查代码写法和需求完成情况": "分别检查代码写法和需求完成情况",
  "其他设置仅查看": "其他设置 · 仅查看",
  "由初始化助手维护": "由初始化助手维护。",
  "组预设仅在任务明确指定时使用": "组预设，仅在任务明确指定时使用。",
  "其他工作": "其他工作",
  "没有其他工作设置": "没有其他工作设置",
  "项修改待确认": "项修改待确认",
  "请按页面提示完成设置": "请按页面提示完成设置。",
  "重新核对": "重新核对",
  "撤销修改": "撤销修改",
  "查看差异": "查看差异",
  "核对修改": "核对修改",
  "原来": "原来：",
  "现在": "现在：",
  "确认后保存保存期间不能继续修改": "确认后保存，保存期间不能继续修改。",
  "返回继续修改": "返回继续修改",
  "确认保存设置": "确认保存设置",
  "已复制粘贴给AI助手即可": "已复制，粘贴给 AI 助手即可",
  "已选中请按C复制": "已选中，请按 ⌘C 复制",
  "修改已撤销已恢复读取时的设置": "修改已撤销，已恢复读取时的设置。",
  "修改还在若要重新读取设置请先撤销修改": "修改还在。若要重新读取设置，请先撤销修改。",
  "读取环境无法使用请让AI助手检查已绑定的Python至少310及": "读取环境无法使用。请让 AI 助手检查已绑定的 Python（至少 3.10）及应用随附的配置工具，再点击重新读取。",
  "正在保存请等待结果": "正在保存，请等待结果…",
  "保存结果待确认请显式检查当前设置": "保存结果待确认。请显式检查当前设置。",
  "设置已在别处更新请读取最新设置并人工核对": "设置已在别处更新。请读取最新设置并人工核对。",
  "保存前检查未通过修改还在请点击重新核对或让AI助手检查环境再确认": "保存前检查未通过，修改还在。请点击“重新核对”或让 AI 助手检查环境，再确认保存。",
  "请参考上次修改重新选择并查看差异": "请参考上次修改，重新选择并查看差异。",
  "当前设置与待保存的设置一致": "当前设置与待保存的设置一致。",
  "当前设置仍无法读取修改还在请让AI助手处理后再次检查": "当前设置仍无法读取，修改还在。请让 AI 助手处理后再次检查。",
  "检查失败修改还在请处理环境后再次检查": "检查失败，修改还在，请处理环境后再次检查。",
  "看板": "看板",
  "Inbox": "Inbox",
  "条目": "条目",
  "零散票": "零散票",
  "展开零散票": "展开查看零散票",
  "收起零散票": "收起零散票",
  "设置": "设置",
  "返回看板": "← 返回看板",
  "读取中": "读取中…",
  "读取失败": "读取失败",
  "重试": "重试",
  "收起左栏": "收起左栏",
  "展开左栏": "展开左栏",
  "收起右栏": "收起右栏",
  "展开右栏": "展开右栏",
  "仓库": "仓库",
  "已结束": "已结束",
  "已归档": "已归档",
  "展开已结束": "展开已结束的 MMF",
  "收起已结束": "收起已结束的 MMF",
  "待归属": "待归属",
  "未派发": "未派发",
  "等待人工": "等待人工",
  "执行中": "执行中",
  "现场": "现场",
  "没有进行中的工作": "本机还没有可显示的 Epic 或 Inbox 条目",
  "选择一张票查看详情": "在图上选择一张票或 MMF 查看详情",
  "交付阶段": "交付阶段",
  "执行状态": "执行状态",
  "依赖": "依赖",
  "无": "无",
  "分支": "分支",
  "打开Linear": "打开 Linear",
  "打开计划审查页": "打开 Plan Review 页",
  "打开合并审查页": "打开 Merge Review 页",
  "看板快照格式不对": "看板快照格式不对，请检查随附的看板工具",
  "更多现场信息": "更多现场信息",
  "来源仓库": "来源仓库",
  "角色": "角色",
  "工作目录": "工作目录",
  "实时状态": "实时状态",
  "更新时间": "更新时间",
  "阻塞原因": "阻塞原因",
  "直属执行": "直属执行",
  "编号": "编号",
  "展开Epic": "展开",
  "收起Epic": "收起",
  "非活跃": "未活跃",
  "状态": "状态",
  "工作树": "工作树",
  "上游": "上游",
  "下游": "下游",
  "尚无": "尚无",
  "无lane": "无 lane",
  "PlanReview页": "Plan Review 页",
  "MergeReview页": "Merge Review 页",
  "LinearIssue": "Linear issue",
  "可选": "可选：",
  "回复Halt说明": "回复 Halt 不在本看板（链接到 Driver 现场）",
  "候选只读说明": "只读：不在这里开 map 或派票",
 "新增任务类型": "新增任务类型",
 "编辑任务类型": "编辑任务类型",
 "任务类型ID": "任务类型 ID",
 "任务类型ID示例": "如 advisory-doc（小写字母、数字和连字符）",
 "显示名称": "显示名称",
 "选用提示": "选用提示（给 Agent 看）",
 "选用提示示例": "如：需要第二意见、架构权衡或输出建议文档时使用",
 "至少保留一个任务类型": "至少需保留一个任务类型",
 "编辑": "编辑",
 "添加": "添加",
 "保存": "保存",
 "已新增": "已新增",
 "已删除": "已删除",
 "没有命名预设": "当前没有命名预设。",
 "模型组": "模型组",
 "模型组说明": "可复用的模型池，支持按顺序、轮换或跨厂商优先路由，供工作模型直接引用。",
 "新增模型组": "新增模型组",
 "编辑模型组": "编辑模型组",
 "模型组ID": "模型组 ID",
 "模型组ID示例": "如 coding-pool（小写字母、数字和连字符）",
 "路由策略": "路由策略",
 "策略顺序": "按顺序",
 "策略轮换": "轮换",
 "策略跨厂商": "跨厂商优先",
 "添加成员": "添加成员",
 "启用": "启用",
 "停用": "停用",
 "已停用": "已停用",
 "直接配置模型": "直接配置模型",
 "使用模型组": "使用模型组",
 "自己执行": "自己执行",
 "转发执行给": "转发执行给",
 "执行模型被引用": "仍有工作把执行转发给它，请先改回自己执行再删除",
 "模型组被引用": "仍有工作或模型组正在引用它，请先解绑再删除",
 "没有模型组": "当前没有模型组。点击右上角新增后，可在工作模型中直接引用。",
 "成员": "成员",
 "个成员": "个成员",
 "个启用": "个启用",
 "无启用成员": "当前组内所有成员都已停用"
};
export const routingLabels: Record<import('./draft').GroupRouting, string> = {
 order: copy.策略顺序,
 rotate: copy.策略轮换,
 different_family: copy.策略跨厂商,
};
export function routingLabel(routing: import('./draft').GroupRouting): string {
 return routingLabels[routing] ?? routing;
}
export function groupErrorText(error: import('./draft').GroupValidationError): string {
 switch (error) {
  case 'invalid_id': return '模型组 ID 只能包含小写字母、数字和连字符，且不能有空格';
  case 'reserved_id': return '该 ID 为系统保留词，不能用作模型组 ID';
  case 'duplicate_id': return '已存在相同 ID 的模型组';
  case 'empty_label': return '请填写有效的显示名称';
  case 'invalid_routing': return '请选择有效的路由策略';
  case 'empty_members': return '模型组至少需要包含一个成员';
  case 'group_in_use': return copy.模型组被引用;
  case 'cycle': return '模型组之间不能互相循环引用';
 }
}
export function taskTypeErrorText(error: import('./draft').TaskTypeValidationError): string {
 switch (error) {
  case 'invalid_id': return '任务类型 ID 只能包含小写字母、数字和连字符，且不能有空格';
  case 'reserved_id': return '该 ID 为系统保留词，不能用作任务类型 ID';
  case 'duplicate_id': return '已存在相同 ID 的任务类型';
  case 'empty_label': return '请填写有效的显示名称';
  case 'last_task_type': return copy.至少保留一个任务类型;
  case 'executor_in_use': return copy.执行模型被引用;
 }
}
export const STAGE_ORDER:readonly import('./board').Stage[]=['spec','tickets','implement','integrate','review','merge_review','merged'];
// 阶段全称对齐锁定原型 v4；读不出的阶段原样显示数据值。
export const stageNames:Record<string,string>={spec:'spec',tickets:'tickets',implement:'实施',integrate:'集成',review:'审查',merge_review:'Merge Review',merged:'合入'};
export const stageLabel=(stage:string)=>stageNames[stage]??stage;
// 状态分组沿用 lane_graph 的五组。
export const laneGroupNames:Record<string,string>={done:'已完成',active:'进行中',review:'待收口',problem:'需处理',void:'作废'};
// 票卡片状态文字：只有 executing 为真显示“执行中”；running 且未确认 working 显示静态“running · 现场 Unknown”；awaiting_human 显示等待人工。
export function ticketStatusText(ticket:Pick<import('./board').Ticket,'lane'|'executing'>):string {
 if(ticket.executing)return copy.执行中;
 if(!ticket.lane)return copy.未派发;
 if(ticket.lane.state==='running'&&ticket.lane.live!=='working')return `${ticket.lane.state} · ${copy.现场} Unknown`;
 if(ticket.lane.state==='awaiting_human')return `${copy.等待人工} · ${ticket.lane.state}`;
 const group=laneGroupNames[ticket.lane.group]??ticket.lane.group;
 return `${group} · ${ticket.lane.state}`;
}
// MMF / Inbox 条目的执行状态摘要；MMF 自身执行中只看直属 lane（mmf.executing），不按子票聚合。
export function mmfStatusText(mmf:Pick<import('./board').Mmf,'executing'|'direct_lanes'|'tickets'|'stage'>):string {
 if(mmf.executing)return copy.执行中;
 const lanes=[...mmf.direct_lanes,...mmf.tickets.flatMap(t=>t.lane?[t.lane]:[])];
 const pick=(fn:(l:import('./board').Lane)=>boolean)=>lanes.find(fn);
 const lane=pick(l=>l.group==='problem')??pick(l=>l.group==='review')??pick(l=>l.state==='running'&&l.live!=='working')??pick(l=>l.state==='awaiting_human')??pick(l=>l.group==='active')??pick(l=>l.group==='done')??lanes[0];
 if(!lane)return mmf.stage==='merged'?laneGroupNames.done!:copy.未派发;
 if(lane.state==='running'&&lane.live!=='working')return `${lane.state} · ${copy.现场} Unknown`;
 if(lane.state==='awaiting_human')return `${copy.等待人工} · ${lane.state}`;
 const group=laneGroupNames[lane.group]??lane.group;
 return `${group} · ${lane.state}`;
}
export function liveStatusLabel(live:import('./board').LiveStatus):string {
 if(live==='working')return copy.执行中;
 if(live==='not_working')return copy.非活跃;
 return 'Unknown';
}
export function issueLinkLabel(url:string):string {
 const m=url.match(/\/issue\/([A-Z]+-\d+)\b/i);
 return m?m[1]!:copy.打开Linear;
}
const families:Record<string,string>={glm:'GLM',minimax:'MiniMax',gpt:'GPT',claude:'Claude',kimi:'Kimi',gemini:'Gemini',deepseek:'DeepSeek',grok:'Grok',k3:'Kimi K3',hy3:'腾讯混元'};
export const sources:Record<string,string>={auto:'自动路由',group:'模型分组',junbo:'骏伯',codex:'OpenAI',claude:'Anthropic',cursor:'Cursor',grok:'xAI','kimi-code-cn':'Kimi Code','workbuddy-ai':'WorkBuddy','google-ai-ultra':'Google AI Ultra','openai-codex':'OpenAI Codex',radius:'Radius',xai:'xAI 直连'};
export function modelLabel(raw:string):string {
 if(!raw)return '请选择模型';
 const parts=raw.split('/'),leaf=parts.pop()!,base=leaf.split('@')[0]!;
 const family=Object.keys(families).find(f=>base===f||base.startsWith(f+'-')||((f==='k3'||f==='hy3')&&base.startsWith(f)));
 const label=family?families[family]+base.slice(family.length).replace(/^-/, ' ').replace(/(?<=\b\d)(?:-\d)+\b/g,v=>v.replaceAll('-','.')).replaceAll('-',' ').replace(/\b[a-z]+/g,v=>v.length<=2?v.toUpperCase():v[0]!.toUpperCase()+v.slice(1)):base;
 const source=parts.filter(p=>p!=='magpie').pop(),context=leaf.match(/@(\d+)k$/)?.[1];
 return label+(source&&sources[source]?` · ${sources[source]}`:'')+(context?` · ${Number(context)/10}万上下文`:'');
}
export function agentLabel(agent:string,route?:SourceEvidence['route']):string {
 if(agent==='claude'&&route==='official')return 'Claude Code · 官方清单';
 if(agent==='codex'&&route==='direct')return 'Codex CLI · 直连 OpenAI';
 return ({pi:'Pi',codex:'Codex CLI',claude:'Claude Code',antigravity:'Antigravity'} as Record<string,string>)[agent]||copy.已配置工具;
}
// unknown + 已安装 + 空模型清单表示尚无完整能力；不匹配来源原因文字。
export function toolOffText(agent:string,reason?:string,context:{evidence?:Pick<Evidence,'sources'|'capabilities'>;selected?:boolean}={}):{text:string;title?:string} {
 const source=context.evidence?.sources[agent],cap=context.evidence?.capabilities[agent];
 reason=['codex','claude','antigravity'].includes(agent)&&source?.route===null&&source.reason?source.reason:reason;
 const unsupported=['codex','claude','antigravity'].includes(agent)&&source?.status==='unknown'&&cap?.binary===true&&Object.keys(cap.models).length===0;
 return {text:context.selected?'当前用不了，可点重新核对':unsupported?'暂不支持：还不能确认它有哪些模型可用':'暂时用不了，可点重新核对',...(reason?{title:reason}:{})};
}
export function effortLabel(effort:string):string {return ({minimal:'最低',low:'低',medium:'中',high:'高',xhigh:'很高',max:'最高',ultra:'极高',none:'不额外思考'} as Record<string,string>)[effort]||effort;}
export type BannerInput={kind:'checking'}|{kind:'unreachable';cause:'gateway'|'call'}|{kind:'saved'}|{kind:'loaded'}|{kind:'recovered'};
export function bannerText(input:BannerInput):string {
 if(input.kind==='unreachable')return (input.cause==='gateway'?'本机模型网关没有响应。':'暂时无法检查可用模型。')+'现在不能换模型；恢复后请点击“重新核对”。备用和候选仍可删除、调序。';
 return {checking:'正在检查哪些模型可以用…',saved:'已保存，新任务会使用新设置',loaded:'已读取当前设置。',recovered:'已重新读取当前设置。'}[input.kind];
}
export function diffVerdict(valid:boolean):string {return valid?'这些修改都可以使用':'有修改还不能用，请返回重新选择';}

export function pickerCount(count:number):string {return `${count} 个可选模型`;}

export function pickerEfforts(efforts:string):string {return `支持的思考程度：${efforts}`;}
export function pickerUnavailable(check:Check,agent?:string,reading=false):string|undefined {
 if(reading)return copy.正在读取本机设置;
 if(check.kind==='unreachable')return bannerText({kind:'unreachable',cause:check.cause==='gateway'?'gateway':'call'});
 if(check.kind!=='checked')return bannerText({kind:'checking'});
 if(agent!==undefined&&check.evidence.sources[agent]?.status!=='ok')return toolOffText(agent,undefined,{evidence:check.evidence,selected:true}).text;
}

export function applyTargetText(t:{name:string;now:string;next:string;same:boolean}):string {return t.same?`${t.name}：已相同`:`${t.name}：${t.now} → ${t.next}`;}

export function applyRefusalText(r:import('./draft').ApplyRefusal,check?:import('./draft').Check):string {
 if(r.kind==='no_target')return '请至少选择一项工作再复制';
 if(r.kind==='not_checked'&&check?.kind==='checking')return '正在核对，请等核对完成后再复制';
 if(r.kind==='not_checked'&&check?.kind==='unreachable')return '核对失败，请点重新核对，完成后再复制';
 if(r.kind==='not_checked')return '核对尚未完成，请在核对完成后复制；若核对失败，请点重新核对';
 switch(r.status.kind){
 case 'checking':return '正在核对，请等核对完成后再复制';
 case 'unverified':return '还未核实这一行，请点重新核对后再复制';
 case 'incomplete':return '请先选完整这一行的运行工具、模型和思考程度再复制';
 case 'tool_off':return '这一行的运行工具当前用不了，请重新核对或换用其他工具再复制';
 case 'model_gone':return '这一行的模型已不在可用列表里，请先换一个能用的模型再复制';
 case 'effort_gone':return '这一行的模型不支持当前思考程度，请先换思考程度再复制';
 }
}

export function applyTriggerLabel(name:string):string {return `把${name}的设置复制到其他工作`;}

export function modelSummary(c:import('./draft').ModelTriple,route?:SourceEvidence['route']):string {
 const agent=agentLabel(c.agent,route);
 return `${agent} · ${modelLabel(c.model)} · ${effortLabel(c.effort)||copy.请选择思考程度}`;
}

export function effortChangedText(from:string,to:string):string {return `思考程度已从“${effortLabel(from)}”改为“${effortLabel(to)}”，新模型不支持“${effortLabel(from)}”`;}

export function reviewPreviewText(p:NonNullable<import('./preview').ReviewPreview['standards']>):{text:string;title?:string} {
 const name=p.selected?modelSummary(p.selected):'';
 const text=p.outcome==='different'?`优先：${name}（和写代码的模型不是同一家）`:p.outcome==='no_different_family'?`没有可换的另一家，按顺序用 ${name}`:p.outcome==='unrecognized'?`有模型认不出出自哪家，按顺序用 ${name}`:'没有可用的检查模型，请重新核对或调整设置';
 return {text,...(p.unrecognized.length?{title:p.unrecognized.map(c=>`${agentLabel(c.agent)} · ${c.model}`).join('；')}:{})};
}
