// 共享无障碍属性辅助：统一 select、图标操作按钮与折叠展开控件的 ARIA 语义。

export function escapeAttr(value: string): string {
 return value.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
}

export function safeDomId(prefix: string, raw: string): string {
 const clean = raw.replace(/[^A-Za-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '');
 return clean ? `${prefix}-${clean}` : prefix;
}

export function selectA11yAttrs(label: string, title?: string): string {
 const parts: string[] = [];
 if (title !== undefined) parts.push(`title="${escapeAttr(title)}"`);
 parts.push(`aria-label="${escapeAttr(label)}"`);
 return parts.join(' ');
}

export function iconButtonA11yAttrs(label: string, title = label): string {
 return `title="${escapeAttr(title)}" aria-label="${escapeAttr(label)}"`;
}

export function disclosureA11yAttrs(expanded: boolean, controls?: string): string {
 const parts = [`aria-expanded="${expanded}"`];
 if (controls) parts.push(`aria-controls="${escapeAttr(controls)}"`);
 return parts.join(' ');
}
