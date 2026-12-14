import {captureFocusSnapshot, restoreFocusSnapshot} from './focus-preserve';

const FOCUSABLE_SELECTOR = [
 'button:not([disabled])',
 'input:not([disabled]):not([type="hidden"])',
 'select:not([disabled])',
 'textarea:not([disabled])',
 'a[href]',
 'summary',
 '[tabindex]:not([tabindex="-1"])',
].join(',');

export function focusableElements(container: ParentNode): HTMLElement[] {
 return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(el => {
  if (el.hidden || el.closest('[hidden]') || el.getAttribute('aria-hidden') === 'true') return false;
  if ((el as HTMLButtonElement).disabled) return false;
  return true;
 });
}

export function trapTabKey(container: HTMLElement, event: KeyboardEvent): boolean {
 if (event.key !== 'Tab') return false;
 const items = focusableElements(container);
 event.preventDefault();
 if (!items.length) return true;
 const doc = container.ownerDocument;
 const active = doc.activeElement as HTMLElement | null;
 const idx = active ? items.indexOf(active) : -1;
 const nextIdx = event.shiftKey
  ? (idx <= 0 ? items.length - 1 : idx - 1)
  : (idx < 0 || idx === items.length - 1 ? 0 : idx + 1);
 items[nextIdx]!.focus({preventScroll: true});
 return true;
}

export function openModalDialog(dialog: HTMLDialogElement): void {
 if (!dialog.open) {
  try {
   if (typeof dialog.showModal === 'function') {
    dialog.showModal();
   } else {
    dialog.setAttribute('open', '');
   }
  } catch {
   dialog.setAttribute('open', '');
  }
  if (!dialog.hasAttribute('open')) {
   dialog.setAttribute('open', '');
  }
 }
 dialog.setAttribute('aria-modal', 'true');
}

export function closeModalDialog(dialog: HTMLDialogElement): void {
 try {
  if (dialog.open && typeof dialog.close === 'function') {
   dialog.close();
  }
 } catch {
  // Fallback below ensures attribute is cleared in partial DOM environments.
 }
 dialog.removeAttribute('open');
}

export interface ModalDialogSpec {
 key: string;
 className: string;
 labelledBy?: string;
 ariaLabel?: string;
 html: string;
 onBind: (dialog: HTMLDialogElement) => void;
 onDismiss: () => void;
}

export class ModalDialogController {
 private dialog: HTMLDialogElement | null = null;
 private activeKey: string | null = null;
 private lastHtml = '';
 private onDismiss: (() => void) | null = null;
 private returnFocusSelector: string | null = null;

 constructor(private host: HTMLElement, private background: HTMLElement) {}

 setReturnFocus(selector: string | null): void {
  if (selector) this.returnFocusSelector = selector;
 }

 sync(spec: ModalDialogSpec | null, options?: {restoreFocus?: boolean}): void {
  if (!spec) {
   this.close(Boolean(options?.restoreFocus));
   return;
  }

  const isSameDialog = this.dialog !== null && this.activeKey === spec.key;
  if (!isSameDialog) {
   this.teardownDialog();
   const doc = this.host.ownerDocument;
   const dialog = doc.createElement('dialog');
   dialog.className = spec.className;
   dialog.setAttribute('aria-modal', 'true');
   if (spec.labelledBy) dialog.setAttribute('aria-labelledby', spec.labelledBy);
   else if (spec.ariaLabel) dialog.setAttribute('aria-label', spec.ariaLabel);

   dialog.addEventListener('cancel', event => {
    event.preventDefault();
    this.onDismiss?.();
   });
   dialog.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
     event.preventDefault();
     this.onDismiss?.();
     return;
    }
    if (event.key === 'Tab') {
     trapTabKey(dialog, event);
    }
   });

   this.dialog = dialog;
   this.activeKey = spec.key;
   this.onDismiss = spec.onDismiss;
   this.lastHtml = spec.html;
   dialog.innerHTML = spec.html;
   this.host.append(dialog);
   this.setBackgroundInert(true);
   openModalDialog(dialog);
   spec.onBind(dialog);
   const first = focusableElements(dialog)[0];
   first?.focus({preventScroll: true});
   return;
  }

  this.onDismiss = spec.onDismiss;
  const dialog = this.dialog!;
  if (spec.labelledBy) {
   dialog.setAttribute('aria-labelledby', spec.labelledBy);
   dialog.removeAttribute('aria-label');
  } else if (spec.ariaLabel) {
   dialog.setAttribute('aria-label', spec.ariaLabel);
   dialog.removeAttribute('aria-labelledby');
  }
  if (this.lastHtml !== spec.html) {
   const snap = captureFocusSnapshot(dialog);
   this.lastHtml = spec.html;
   dialog.innerHTML = spec.html;
   spec.onBind(dialog);
   if (!restoreFocusSnapshot(dialog, snap)) {
    focusableElements(dialog)[0]?.focus({preventScroll: true});
   }
  }
  this.setBackgroundInert(true);
  openModalDialog(dialog);
 }

 close(restoreFocus = false): void {
  const hadDialog = this.dialog !== null;
  const selector = this.returnFocusSelector;
  this.teardownDialog();
  this.setBackgroundInert(false);
  if (hadDialog) {
   this.returnFocusSelector = null;
   if (restoreFocus && selector) {
    try {
     const target = this.background.querySelector<HTMLElement>(selector);
     if (target && !target.hidden && !(target as HTMLButtonElement).disabled) {
      target.focus({preventScroll: true});
     }
    } catch {
     // Ignore invalid selector.
    }
   }
  }
 }

 private teardownDialog(): void {
  if (this.dialog) {
   closeModalDialog(this.dialog);
   this.dialog.remove();
   this.dialog = null;
  }
  this.activeKey = null;
  this.lastHtml = '';
  this.onDismiss = null;
 }

 private setBackgroundInert(inert: boolean): void {
  if (inert) {
   this.background.setAttribute('inert', '');
   this.background.setAttribute('aria-hidden', 'true');
  } else {
   this.background.removeAttribute('inert');
   this.background.removeAttribute('aria-hidden');
  }
 }
}
