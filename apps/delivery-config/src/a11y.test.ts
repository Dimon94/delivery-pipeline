import {expect,test} from 'bun:test';
import {disclosureA11yAttrs,escapeAttr,iconButtonA11yAttrs,safeDomId,selectA11yAttrs} from './a11y';

test('escapeAttr escapes HTML attribute special characters',()=>{
 expect(escapeAttr(`a&b<c>"d"'e'`)).toBe('a&amp;b&lt;c&gt;&quot;d&quot;&#39;e&#39;');
});

test('safeDomId normalizes arbitrary tokens into stable DOM IDs',()=>{
 expect(safeDomId('group-members','coding-pool')).toBe('group-members-coding-pool');
 expect(safeDomId('mmf-edge-label','1-M1>M2')).toBe('mmf-edge-label-1-M1-M2');
 expect(safeDomId('panel','///')).toBe('panel');
});

test('selectA11yAttrs builds aria-label with optional escaped title',()=>{
 expect(selectA11yAttrs('规划 · 绑定模型组')).toBe('aria-label="规划 · 绑定模型组"');
 expect(selectA11yAttrs('规划 · 模型','GPT "6.1"')).toBe('title="GPT &quot;6.1&quot;" aria-label="规划 · 模型"');
});

test('iconButtonA11yAttrs builds title and aria-label',()=>{
 expect(iconButtonA11yAttrs('上移 · 成员 2')).toBe('title="上移 · 成员 2" aria-label="上移 · 成员 2"');
 expect(iconButtonA11yAttrs('上移 · 成员 2','上移一位 · 成员 2')).toBe('title="上移一位 · 成员 2" aria-label="上移 · 成员 2"');
});

test('disclosureA11yAttrs builds aria-expanded and optional aria-controls',()=>{
 expect(disclosureA11yAttrs(false)).toBe('aria-expanded="false"');
 expect(disclosureA11yAttrs(true,'help-panel')).toBe('aria-expanded="true" aria-controls="help-panel"');
 expect(disclosureA11yAttrs(false,'board-left')).toBe('aria-expanded="false" aria-controls="board-left"');
});
