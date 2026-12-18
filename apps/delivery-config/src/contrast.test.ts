import {describe,expect,test} from 'bun:test';
import {readFileSync} from 'fs';

const cssText=readFileSync(new URL('./style.css',import.meta.url),'utf8');

type RGB=[number,number,number];
type Theme='dark'|'light';

function parseThemeTokens(css:string,theme:Theme):Record<string,string>{
 const re=new RegExp(`@media\\s*\\(prefers-color-scheme\\s*:\\s*${theme}\\)\\s*\\{\\s*:root\\s*\\{([^}]*)\\}`,'i');
 const match=css.match(re);
 if(!match)throw new Error(`Missing :root block for prefers-color-scheme:${theme}`);
 const tokens:Record<string,string>={};
 for(const decl of match[1]!.split(';')){
  const idx=decl.indexOf(':');
  if(idx===-1)continue;
  const key=decl.slice(0,idx).trim();
  const val=decl.slice(idx+1).trim();
  if(key.startsWith('--'))tokens[key]=val;
 }
 return tokens;
}

function parseColor(raw:string,backdrop?:RGB):RGB{
 const s=raw.trim();
 if(s.startsWith('#')){
  const hex=s.slice(1);
  if(hex.length===3){
   return [
    parseInt(hex[0]!+hex[0]!,16),
    parseInt(hex[1]!+hex[1]!,16),
    parseInt(hex[2]!+hex[2]!,16),
   ];
  }
  if(hex.length===6){
   return [
    parseInt(hex.slice(0,2),16),
    parseInt(hex.slice(2,4),16),
    parseInt(hex.slice(4,6),16),
   ];
  }
 }
 const rgba=s.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)$/i);
 if(rgba){
  const fg:RGB=[Number(rgba[1]),Number(rgba[2]),Number(rgba[3])];
  const alpha=rgba[4]===undefined?1:Number(rgba[4]);
  if(alpha>=1)return fg;
  if(!backdrop)throw new Error(`Backdrop required to composite translucent color: ${s}`);
  return blendSrgb(fg,backdrop,alpha);
 }
 throw new Error(`Unsupported color format: ${raw}`);
}

function blendSrgb(fg:RGB,bg:RGB,weight:number):RGB{
 return [
  fg[0]*weight+bg[0]*(1-weight),
  fg[1]*weight+bg[1]*(1-weight),
  fg[2]*weight+bg[2]*(1-weight),
 ];
}

function relativeLuminance([r,g,b]:RGB):number{
 const toLinear=(channel:number)=>{
  const c=channel/255;
  return c<=0.04045?c/12.92:Math.pow((c+0.055)/1.055,2.4);
 };
 return 0.2126*toLinear(r)+0.7152*toLinear(g)+0.0722*toLinear(b);
}

function contrastRatio(fg:RGB,bg:RGB):number{
 const l1=relativeLuminance(fg);
 const l2=relativeLuminance(bg);
 const lighter=Math.max(l1,l2);
 const darker=Math.min(l1,l2);
 return (lighter+0.05)/(darker+0.05);
}

const themes:Record<Theme,Record<string,string>>={
 dark:parseThemeTokens(cssText,'dark'),
 light:parseThemeTokens(cssText,'light'),
};

function color(theme:Theme,token:string):RGB{
 const raw=themes[theme][token];
 if(!raw)throw new Error(`Token ${token} is not defined in ${theme} theme`);
 const bg=token==='--bg'?undefined:parseColor(themes[theme]['--bg']!);
 return parseColor(raw,bg);
}

describe('WCAG 2.2 AA contrast tokens (SC 1.4.3, 1.4.11, 2.4.7)',()=>{
 for(const theme of ['dark','light'] as const){
  test(`${theme} theme: normal text tokens meet >= 4.5:1 across surfaces`,()=>{
   const surfaces=['--bg','--card','--card-2','--pill','--selected','--pop-bg'];
   for(const fgToken of ['--ink','--fg-2','--muted']){
    for(const bgToken of surfaces){
     const ratio=contrastRatio(color(theme,fgToken),color(theme,bgToken));
     expect(ratio,`${theme} ${fgToken} on ${bgToken} (${ratio.toFixed(2)}:1)`).toBeGreaterThanOrEqual(4.5);
    }
   }

   const faintSurfaces=['--bg','--card','--card-2','--pill','--accent-bg','--selected'];
   for(const bgToken of faintSurfaces){
    const ratio=contrastRatio(color(theme,'--faint'),color(theme,bgToken));
    expect(ratio,`${theme} --faint on ${bgToken} (${ratio.toFixed(2)}:1)`).toBeGreaterThanOrEqual(4.5);
   }

   for(const bgToken of ['--bg','--card','--card-2','--pill','--accent-bg','--selected','--pop-bg']){
    const ratio=contrastRatio(color(theme,'--accent'),color(theme,bgToken));
    expect(ratio,`${theme} --accent on ${bgToken} (${ratio.toFixed(2)}:1)`).toBeGreaterThanOrEqual(4.5);
   }

   const accentBtnRatio=contrastRatio(color(theme,'--accent-fg'),color(theme,'--accent'));
   expect(accentBtnRatio,`${theme} --accent-fg on --accent (${accentBtnRatio.toFixed(2)}:1)`).toBeGreaterThanOrEqual(4.5);
  });

  test(`${theme} theme: status, tinted notice, and badge tokens meet >= 4.5:1`,()=>{
   const bg=color(theme,'--bg');
   const card=color(theme,'--card');
   const green=color(theme,'--green');
   const amber=color(theme,'--amber');
   const red=color(theme,'--red');
   const redFg=color(theme,'--red-fg');
   const purple=color(theme,'--purple');

   const checks:Array<[string,RGB,RGB]>=[
    ['--green on --bg',green,bg],
    ['--green on --card',green,card],
    ['--green on 8% tint (.tag.ok)',green,blendSrgb(green,card,0.08)],
    ['--green on 10% tint (.notice.success/.is-ok)',green,blendSrgb(green,card,0.10)],
    ['--amber on --bg',amber,bg],
    ['--amber on --card',amber,card],
    ['--amber on 10% tint (.tag.warn/.notice)',amber,blendSrgb(amber,card,0.10)],
    ['--amber on 12% tint (.is-warn)',amber,blendSrgb(amber,card,0.12)],
    ['--amber on 16% tint (.inbox-attribution)',amber,blendSrgb(amber,card,0.16)],
    ['--red on --bg',red,bg],
    ['--red on --card',red,card],
    ['--red on 7% tint (.board-error-item)',red,blendSrgb(red,card,0.07)],
    ['--red on 9% tint (.detail-halt)',red,blendSrgb(red,card,0.09)],
    ['--red-fg on --red (.tk-h)',redFg,red],
    ['--purple on --bg',purple,bg],
    ['--purple on --card (.kind-launch/.st-awaiting_human)',purple,card],
   ];

   for(const [label,fg,surface] of checks){
    const ratio=contrastRatio(fg,surface);
    expect(ratio,`${theme} ${label} (${ratio.toFixed(2)}:1)`).toBeGreaterThanOrEqual(4.5);
   }
  });

  test(`${theme} theme: interactive control borders (--control-line) and focus rings (--accent) meet >= 3.0:1`,()=>{
   const controlLine=color(theme,'--control-line');
   for(const bgToken of ['--bg','--card','--card-2','--pill']){
    const ratio=contrastRatio(controlLine,color(theme,bgToken));
    expect(ratio,`${theme} --control-line on ${bgToken} (${ratio.toFixed(2)}:1)`).toBeGreaterThanOrEqual(3.0);
   }

   const accent=color(theme,'--accent');
   for(const bgToken of ['--bg','--card','--card-2','--pill','--selected','--pop-bg']){
    const ratio=contrastRatio(accent,color(theme,bgToken));
    expect(ratio,`${theme} focus ring --accent on ${bgToken} (${ratio.toFixed(2)}:1)`).toBeGreaterThanOrEqual(3.0);
   }
  });
 }

 test('style.css enforces semantic tokens, select inheritance, and visible picker focus',()=>{
  expect(cssText).not.toContain('var(--fg)');
  expect(cssText).toMatch(/button,\s*input,\s*select\s*\{[^}]*font:\s*inherit[^}]*color:\s*inherit/);
  expect(cssText).not.toMatch(/\.option:focus-visible\s*\{[^}]*outline:\s*0\b/);
  expect(cssText).toMatch(/\.option:focus-visible\s*\{[^}]*outline:\s*2px solid var\(--accent\)[^}]*outline-offset:\s*-2px/);
  expect(cssText).toMatch(/\.model-popup \.option\.active\s*\{[^}]*outline:\s*2px solid var\(--accent\)[^}]*outline-offset:\s*-2px/);

  expect(cssText).toMatch(/\.tk-h\s*\{[^}]*color:\s*var\(--red-fg\)/);
  expect(cssText).toMatch(/\.mmf-edge-label\.kind-start\s*\{[^}]*color:\s*var\(--amber\)/);
  expect(cssText).toMatch(/\.mmf-edge-label\.kind-launch\s*\{[^}]*color:\s*var\(--purple\)/);
  expect(cssText).toMatch(/\.tk-st\.st-awaiting_human\s*\{[^}]*color:\s*var\(--purple\)/);
  expect(cssText).toMatch(/\.group-bind-select\s*\{[^}]*border:\s*1px solid var\(--control-line\)[^}]*color:\s*var\(--ink\)/);

  const controlBorderPatterns=[
   /\.plain\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.apply-trigger\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.task-dialog-field input,\s*\.task-dialog-field select\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.qchip\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.fallback-actions \.promote-btn\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.fallback-actions \.order-btn\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.guide-card textarea\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /#board-view \.app-bar \.plain\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.inbox-item\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.graph-mmf\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
   /\.graph-ticket\s*\{[^}]*border:\s*1px solid var\(--control-line\)/,
  ];
  for(const pattern of controlBorderPatterns){
   expect(cssText).toMatch(pattern);
  }
 });
});
