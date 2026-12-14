import { describe, expect, test } from 'bun:test';
import { readFileSync } from 'node:fs';
import { Window } from 'happy-dom';
import {
  HIGH_CONTRAST_QUERY,
  REDUCED_MOTION_QUERY,
  REDUCED_TRANSPARENCY_QUERY,
  initSurface,
  resolveSurface,
  type HostSurfaceState,
} from './surface';

class FakeMediaQueryList {
  matches: boolean;
  private listeners = new Set<() => void>();

  constructor(matches: boolean) {
    this.matches = matches;
  }

  addEventListener(_type: 'change', listener: () => void) {
    this.listeners.add(listener);
  }

  removeEventListener(_type: 'change', listener: () => void) {
    this.listeners.delete(listener);
  }

  setMatches(next: boolean) {
    this.matches = next;
    for (const listener of this.listeners) {
      listener();
    }
  }
}

describe('surface fallback resolution', () => {
  test('resolves glass only when vibrancy is active and no OS/media overrides are set', () => {
    const active: HostSurfaceState = {
      vibrancy: true,
      reduce_transparency: false,
      high_contrast: false,
    };
    expect(resolveSurface(active, { reduceTransparency: false, highContrast: false })).toBe('glass');
    expect(resolveSurface(active, { reduceTransparency: true, highContrast: false })).toBe('solid');
    expect(resolveSurface(active, { reduceTransparency: false, highContrast: true })).toBe('solid');
    expect(resolveSurface({ ...active, reduce_transparency: true }, { reduceTransparency: false, highContrast: false })).toBe('solid');
    expect(resolveSurface({ ...active, high_contrast: true }, { reduceTransparency: false, highContrast: false })).toBe('solid');
    expect(resolveSurface({ ...active, vibrancy: false }, { reduceTransparency: false, highContrast: false })).toBe('solid');
    expect(resolveSurface(undefined, { reduceTransparency: false, highContrast: false })).toBe('solid');
  });

  test('initSurface applies data-surface in happy-dom and reacts to media query changes', async () => {
    const win = new Window({ width: 1100, height: 850 });
    const doc = win.document;
    const queries = new Map<string, FakeMediaQueryList>([
      [REDUCED_TRANSPARENCY_QUERY, new FakeMediaQueryList(false)],
      [HIGH_CONTRAST_QUERY, new FakeMediaQueryList(false)],
      [REDUCED_MOTION_QUERY, new FakeMediaQueryList(false)],
    ]);

    const controller = initSurface({
      doc: doc as unknown as Document,
      win: {
        matchMedia: (q: string) => queries.get(q) ?? new FakeMediaQueryList(false),
      },
      call: async () => ({
        vibrancy: true,
        reduce_transparency: false,
        high_contrast: false,
        reduce_motion: false,
        surface: 'glass',
      }),
    });

    // Starts solid before RPC resolves, then switches to glass.
    expect(doc.documentElement.getAttribute('data-surface')).toBe('solid');
    expect(await controller.ready).toBe('glass');
    expect(doc.documentElement.getAttribute('data-surface')).toBe('glass');
    expect(doc.documentElement.hasAttribute('data-reduced-motion')).toBe(false);

    // Toggling Reduce Transparency switches to solid immediately.
    queries.get(REDUCED_TRANSPARENCY_QUERY)!.setMatches(true);
    expect(doc.documentElement.getAttribute('data-surface')).toBe('solid');
    queries.get(REDUCED_TRANSPARENCY_QUERY)!.setMatches(false);
    expect(doc.documentElement.getAttribute('data-surface')).toBe('glass');

    // Toggling Increase Contrast switches to solid immediately.
    queries.get(HIGH_CONTRAST_QUERY)!.setMatches(true);
    expect(doc.documentElement.getAttribute('data-surface')).toBe('solid');
    queries.get(HIGH_CONTRAST_QUERY)!.setMatches(false);
    expect(doc.documentElement.getAttribute('data-surface')).toBe('glass');

    // Toggling Reduce Motion sets data-reduced-motion without forcing solid.
    queries.get(REDUCED_MOTION_QUERY)!.setMatches(true);
    expect(doc.documentElement.getAttribute('data-reduced-motion')).toBe('reduce');
    expect(doc.documentElement.getAttribute('data-surface')).toBe('glass');

    controller.dispose();
  });

  test('initSurface falls back to solid when Host.SurfaceState RPC fails', async () => {
    const win = new Window({ width: 1100, height: 850 });
    const doc = win.document;

    const controller = initSurface({
      doc: doc as unknown as Document,
      win: {},
      call: async () => {
        throw new Error('Host.SurfaceState unavailable');
      },
    });

    expect(await controller.ready).toBe('solid');
    expect(doc.documentElement.getAttribute('data-surface')).toBe('solid');
    controller.dispose();
  });
});

describe('style.css glass, accessibility, and reduced-motion contracts', () => {
  const css = readFileSync(new URL('./style.css', import.meta.url), 'utf8');

  test('defines transparent html/body under data-surface="glass" and translucent tokens', () => {
    expect(css).toContain('html[data-surface="glass"],html[data-surface="glass"] body{background:transparent}');
    expect(css).toContain(':root[data-surface="glass"]');
    expect(css).toContain('--chrome-bg:rgba(');
    expect(css).toContain('.app-bar{');
    expect(css).toContain('background:var(--chrome-bg)');
    expect(css).toContain('.board-left{background:var(--chrome-bg)');
    expect(css).toContain('.board-right{background:var(--chrome-bg)');
  });

  test('includes solid, prefers-reduced-transparency, and prefers-contrast fallbacks', () => {
    expect(css).toContain('html[data-surface="solid"],html[data-surface="solid"] body{background:var(--bg)}');
    expect(css).toContain('@media (prefers-reduced-transparency:reduce)');
    expect(css).toContain('@media (prefers-contrast:more)');
  });

  test('disables opacity transitions on graph elements under prefers-reduced-motion', () => {
    expect(css).toContain(
      '@media (prefers-reduced-motion: reduce){.exec-ring-path{animation:none}.mmf-edge-label,.graph-root,.graph-mmf,.graph-ticket{transition:none!important}}',
    );
  });

  test('does not stack backdrop-filter blur on non-overlay base panes', () => {
    for (const selector of ['.app-bar', '.board-left', '.board-right', '.card', '.pill']) {
      const escaped = selector.replace('.', '\\.');
      const re = new RegExp(`${escaped}\\{[^}]*backdrop-filter`, 'g');
      expect(css.match(re)).toBeNull();
    }
  });
});
