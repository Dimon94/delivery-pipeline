// 只调用已安装 Pi 的原生纯解析接口（不限版本）；不运行 main/session/auth/inference。
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const load = p => import(pathToFileURL(`${input.package}/${p}`).href);
const {parseArgs} = await load('dist/cli/args.js');
const {ModelConfig} = await load('dist/core/model-config.js');
const {resolveCliModel, findExactModelReferenceMatch} = await load('dist/core/model-resolver.js');
const {getSupportedThinkingLevels, clampThinkingLevel} = await load('node_modules/@earendil-works/pi-ai/dist/models.js');
const config = await ModelConfig.load(input.models_path);
if (config.getError()) throw Error('native models.json validation failed');
const models = config.getProviderIds().flatMap(provider => {
  const c = config.getProvider(provider);
  return (c.models ?? []).map(m => ({...m, provider, api: m.api ?? c.api}));
});
let runtimeModels = null;
const loadRuntimeModels = async () => {
  if (runtimeModels !== null) return runtimeModels;
  try {
    const {ModelRuntime} = await load('dist/core/model-runtime.js');
    const rt = await ModelRuntime.create({allowModelNetwork: false, signal: AbortSignal.timeout(15_000)});
    runtimeModels = [...(await rt.getAvailable(undefined, {signal: AbortSignal.timeout(15_000)}))];
  } catch {
    runtimeModels = [];
  }
  return runtimeModels;
};
const results = [];
for (const identity of input.identities) {
  const args = parseArgs(['--approve', '--model', identity.model, '--thinking', identity.effort]);
  let pool = models;
  let exact = findExactModelReferenceMatch(identity.model, pool);
  if (!exact) {
    const available = await loadRuntimeModels();
    exact = findExactModelReferenceMatch(identity.model, available);
    if (exact) pool = available;
  }
  if (!exact) {
    results.push({identity, status:'unknown', reason:'exact registered native model source missing'});
    continue;
  }
  const resolved = resolveCliModel({cliModel:args.model, cliThinking:args.thinking,
    modelRuntime:{getModels:()=>pool, hasConfiguredAuth:()=>false}});
  if (args.model !== identity.model || args.thinking !== identity.effort ||
      args.diagnostics.length || args.unknownFlags.size || resolved.error || resolved.warning ||
      resolved.model?.provider !== exact.provider || resolved.model?.id !== exact.id) {
    results.push({identity,status:'unavailable',reason:'native argument/model parser rejected exact target'});
    continue;
  }
  if (!exact.api) {
    results.push({identity,status:'unknown',reason:'native per-model API/thinking mapping source missing'});
    continue;
  }
  const levels = getSupportedThinkingLevels(exact);
  const map = exact.thinkingLevelMap && typeof exact.thinkingLevelMap === 'object' ? exact.thinkingLevelMap : null;
  if (!levels.includes(identity.effort) || clampThinkingLevel(exact, identity.effort) !== identity.effort ||
      (map && Object.hasOwn(map, identity.effort) && map[identity.effort] !== identity.effort)) {
    results.push({identity,status:'unavailable',reason:'native model thinking level rejected or remapped'});
    continue;
  }
  results.push({identity,status:'runnable',reason:'native exact CLI parse, model resolution and unchanged thinking level accepted'});
}
console.log(JSON.stringify(results));
