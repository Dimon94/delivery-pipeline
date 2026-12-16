export interface FocusSnapshot {
 selectors: string[];
 selectionStart: number | null;
 selectionEnd: number | null;
 selectionDirection: 'forward' | 'backward' | 'none' | null;
}

function escapeAttr(value: string): string {
 return value.replace(/\\/g, '\\\\').replace(/"/g, '\\"');
}

function attr(name: string, value: string): string {
 return `[${name}="${escapeAttr(value)}"]`;
}

function isHiddenWithin(el: HTMLElement, root: HTMLElement): boolean {
 let cur: HTMLElement | null = el;
 while (cur && cur !== root) {
  if (cur.hidden || cur.hasAttribute('inert')) return true;
  cur = cur.parentElement;
 }
 return false;
}

function isFocusable(el: Element | null, root: HTMLElement): el is HTMLElement {
 if (!el || !(el instanceof el.ownerDocument.defaultView!.HTMLElement)) return false;
 if (isHiddenWithin(el, root)) return false;
 if ((el as HTMLButtonElement | HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement).disabled) return false;
 return true;
}

function boardRegionPrefix(el: HTMLElement): string | null {
 if (el.closest('.app-bar')) return '.app-bar ';
 if (el.closest('#board-left')) return '#board-left ';
 if (el.closest('#board-right')) return '#board-right ';
 if (el.closest('.board-col-head')) return '.board-col-head ';
 if (el.closest('.board-center')) return '.board-center ';
 return null;
}

function boardClassSuffix(el: HTMLElement): string {
 for (const cls of ['board-summary-toggle', 'graph-summary', 'board-mmf-entry', 'graph-ticket', 'detail-chip', 'graph-mmf', 'graph-candidate', 'inbox-select', 'inbox-toggle', 'epic-toggle', 'board-entry', 'col-close']) {
  if (el.classList.contains(cls)) return `.${cls}`;
 }
 return '';
}

function selectorsForElement(el: HTMLElement): string[] {
 const selectors: string[] = [];
 const push = (sel: string | null | undefined) => {
  if (sel && !selectors.includes(sel)) selectors.push(sel);
 };

 if (el.id) {
  push(attr('id', el.id));
 }

 const {
  path,
  field,
  taskField,
  groupField,
  queue,
  groupExpand,
  editTask,
  editGroup,
  removeTask,
  removeGroup,
  bindGroup,
  budget,
  applyFrom,
  focus,
  work,
  review,
  groupMember,
  action,
  index,
  board,
  group,
  map,
  ticket,
  candidate,
  href,
 } = el.dataset;

 if (path && field) {
  push(`${attr('data-path', path)}${attr('data-field', field)}`);
  push(`${attr('data-path', path)}[data-field="agent"]`);
 }
 if (taskField) {
  push(attr('data-task-field', taskField));
 }
 if (groupField) {
  push(attr('data-group-field', groupField));
 }
 if (queue) {
  push(attr('data-queue', queue));
 }
 if (groupExpand) {
  push(attr('data-group-expand', groupExpand));
 }
 if (editTask) {
  push(attr('data-edit-task', editTask));
  push('[data-edit-task]');
  push('#add-task-type');
 }
 if (editGroup) {
  push(attr('data-edit-group', editGroup));
  push('[data-edit-group]');
  push('#add-group');
 }
 if (removeTask) {
  push(attr('data-remove-task', removeTask));
  push('[data-remove-task]');
  push('#add-task-type');
 }
 if (removeGroup) {
  push(attr('data-remove-group', removeGroup));
  push('[data-remove-group]');
  push('#add-group');
 }
 if (bindGroup) {
  push(attr('data-bind-group', bindGroup));
  push(`${attr('data-task-row', bindGroup)} button`);
 }
 if (budget) {
  push(attr('data-budget', budget));
 }
 if (applyFrom) {
  push(attr('data-apply-from', applyFrom));
  push(`${attr('data-path', applyFrom)}[data-field="model"]`);
 }
 if (focus && field) {
  push(`${attr('data-focus', focus)}${attr('data-field', field)}`);
  push(`${attr('data-path', focus)}${attr('data-field', field)}`);
 }
 if (work && action) {
  const base = `${attr('data-work', work)}${attr('data-action', action)}`;
  if (index !== undefined) {
   push(`${base}${attr('data-index', index)}`);
   const idx = Number(index);
   if (Number.isInteger(idx) && idx > 0) {
    push(`${base}${attr('data-index', String(idx - 1))}`);
   }
  }
  push(`${attr('data-work', work)}[data-action="add"]`);
  push(attr('data-queue', `work.${work}`));
 }
 if (review && action) {
  const base = `${attr('data-review', review)}${attr('data-action', action)}`;
  if (index !== undefined) {
   push(`${base}${attr('data-index', index)}`);
   const idx = Number(index);
   if (Number.isInteger(idx) && idx > 0) {
    push(`${base}${attr('data-index', String(idx - 1))}`);
   }
  }
  push(`${attr('data-review', review)}[data-action="add"]`);
  push(attr('data-queue', review));
 }
 if (groupMember && action) {
  const base = `${attr('data-group-member', groupMember)}${attr('data-action', action)}`;
  if (index !== undefined) {
   push(`${base}${attr('data-index', index)}`);
   const idx = Number(index);
   if (Number.isInteger(idx) && idx > 0) {
    push(`${base}${attr('data-index', String(idx - 1))}`);
   }
  }
  push(`${attr('data-group-member', groupMember)}[data-action="add"]`);
  push(attr('data-group-expand', groupMember));
 }
 if (board) {
  let parts = attr('data-board', board);
  if (group) parts += attr('data-group', group);
  if (map) parts += attr('data-map', map);
  if (ticket) parts += attr('data-ticket', ticket);
  if (candidate) parts += attr('data-candidate', candidate);
  if (href) parts += attr('data-href', href);

  const region = boardRegionPrefix(el);
  const cls = boardClassSuffix(el);
  if (region && cls) push(`${region}${cls}${parts}`);
  if (cls) push(`${cls}${parts}`);
  if (region) push(`${region}${parts}`);
  push(parts);

  // Logical fallbacks when a panel close button hides its own panel or an item disappears.
  if (board === 'left' || board === 'right') {
   push(`.app-bar ${attr('data-board', board)}`);
  } else if (board === 'ticket' && map) {
   push(`.graph-ticket[data-board="ticket"]${attr('data-map', map)}`);
   push(`.graph-mmf[data-board="mmf"]${attr('data-map', map)}`);
  } else if (board === 'side-mmf' && group) {
   push(`[data-board="group"]${attr('data-group', group)}`);
   push('[data-board="toggle-inbox"]');
  }
 }

 if (el.tagName === 'SUMMARY') {
  if (el.closest('details[data-board-ended]')) push('details[data-board-ended] > summary');
  else if (el.closest('details.detail-more')) push('details.detail-more > summary');
  else if (el.closest('details.read-only')) push('details.read-only > summary');
  else if (el.closest('details#model-groups')) push('#model-groups > summary');
 }

 return selectors;
}

export function selectorForElement(el: HTMLElement | null): string | null {
 if (!el) return null;
 return selectorsForElement(el)[0] ?? null;
}

export function captureFocusSnapshot(root: HTMLElement): FocusSnapshot | null {
 const doc = root.ownerDocument;
 const active = doc.activeElement;
 if (!active || !(active instanceof doc.defaultView!.HTMLElement)) return null;
 if (!root.contains(active)) return null;

 const selectors = selectorsForElement(active);
 if (!selectors.length) return null;

 let selectionStart: number | null = null;
 let selectionEnd: number | null = null;
 let selectionDirection: 'forward' | 'backward' | 'none' | null = null;
 if (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA') {
  try {
   const input = active as HTMLInputElement | HTMLTextAreaElement;
   if (typeof input.selectionStart === 'number' && typeof input.selectionEnd === 'number') {
    selectionStart = input.selectionStart;
    selectionEnd = input.selectionEnd;
    selectionDirection = input.selectionDirection;
   }
  } catch {
   // Some input types (e.g. number) throw InvalidStateError when reading selectionStart.
  }
 }

 return {selectors, selectionStart, selectionEnd, selectionDirection};
}

export function restoreFocusSnapshot(root: HTMLElement, snapshot: FocusSnapshot | null): boolean {
 if (!snapshot) return false;
 for (const sel of snapshot.selectors) {
  let candidate: Element | null = null;
  try {
   candidate = root.querySelector(sel);
  } catch {
   continue;
  }
  if (!isFocusable(candidate, root)) continue;
  candidate.focus({preventScroll: true});
  if (
   snapshot.selectionStart !== null &&
   snapshot.selectionEnd !== null &&
   (candidate.tagName === 'INPUT' || candidate.tagName === 'TEXTAREA')
  ) {
   try {
    (candidate as HTMLInputElement | HTMLTextAreaElement).setSelectionRange(
     snapshot.selectionStart,
     snapshot.selectionEnd,
     snapshot.selectionDirection ?? undefined,
    );
   } catch {
    // Ignore unsupported input types.
   }
  }
  return true;
 }
 return false;
}
