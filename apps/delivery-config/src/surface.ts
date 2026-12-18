export type SurfaceMode = 'glass' | 'solid';

export type HostSurfaceState = {
  vibrancy: boolean;
  reduce_transparency: boolean;
  high_contrast: boolean;
  reduce_motion?: boolean;
  surface?: SurfaceMode;
};

export type SurfaceMediaState = {
  reduceTransparency: boolean;
  highContrast: boolean;
  reduceMotion: boolean;
};

export const REDUCED_TRANSPARENCY_QUERY = '(prefers-reduced-transparency: reduce)';
export const HIGH_CONTRAST_QUERY = '(prefers-contrast: more)';
export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

type MediaQueryLike = {
  matches: boolean;
  addEventListener?: (type: 'change', listener: () => void) => void;
  removeEventListener?: (type: 'change', listener: () => void) => void;
  addListener?: (listener: () => void) => void;
  removeListener?: (listener: () => void) => void;
};

export type SurfaceController = {
  ready: Promise<SurfaceMode>;
  refresh: () => Promise<SurfaceMode>;
  current: () => SurfaceMode;
  dispose: () => void;
};

export function resolveSurface(
  host: HostSurfaceState | undefined,
  media: Pick<SurfaceMediaState, 'reduceTransparency' | 'highContrast'>,
): SurfaceMode {
  if (!host?.vibrancy) return 'solid';
  if (host.reduce_transparency || host.high_contrast) return 'solid';
  if (media.reduceTransparency || media.highContrast) return 'solid';
  return 'glass';
}

function queryMedia(win: { matchMedia?: (query: string) => MediaQueryLike }, query: string): MediaQueryLike | undefined {
  if (typeof win.matchMedia !== 'function') return undefined;
  try {
    return win.matchMedia(query);
  } catch {
    return undefined;
  }
}

function subscribeMedia(mql: MediaQueryLike | undefined, listener: () => void): () => void {
  if (!mql) return () => {};
  if (typeof mql.addEventListener === 'function') {
    mql.addEventListener('change', listener);
    return () => mql.removeEventListener?.('change', listener);
  }
  if (typeof mql.addListener === 'function') {
    mql.addListener(listener);
    return () => mql.removeListener?.(listener);
  }
  return () => {};
}

export function initSurface(options: {
  doc: Document;
  win: { matchMedia?: (query: string) => MediaQueryLike };
  call: () => Promise<HostSurfaceState>;
}): SurfaceController {
  const { doc, win, call } = options;
  let hostState: HostSurfaceState | undefined;
  let disposed = false;

  const transparencyMql = queryMedia(win, REDUCED_TRANSPARENCY_QUERY);
  const contrastMql = queryMedia(win, HIGH_CONTRAST_QUERY);
  const motionMql = queryMedia(win, REDUCED_MOTION_QUERY);

  const readMedia = (): SurfaceMediaState => ({
    reduceTransparency: Boolean(transparencyMql?.matches),
    highContrast: Boolean(contrastMql?.matches),
    reduceMotion: Boolean(motionMql?.matches),
  });

  const apply = (): SurfaceMode => {
    const media = readMedia();
    const mode = resolveSurface(hostState, media);
    doc.documentElement.setAttribute('data-surface', mode);
    const reducedMotion = Boolean(hostState?.reduce_motion || media.reduceMotion);
    if (reducedMotion) {
      doc.documentElement.setAttribute('data-reduced-motion', 'reduce');
    } else {
      doc.documentElement.removeAttribute('data-reduced-motion');
    }
    return mode;
  };

  // Start in solid fallback synchronously until host vibrancy state resolves.
  apply();

  const onMediaChange = () => {
    if (disposed) return;
    apply();
  };

  const unsubs = [
    subscribeMedia(transparencyMql, onMediaChange),
    subscribeMedia(contrastMql, onMediaChange),
    subscribeMedia(motionMql, onMediaChange),
  ];

  const refresh = async (): Promise<SurfaceMode> => {
    try {
      const next = await call();
      if (!disposed && next && typeof next === 'object') {
        hostState = next;
      }
    } catch {
      if (!disposed) {
        hostState = undefined;
      }
    }
    if (disposed) {
      return resolveSurface(hostState, readMedia());
    }
    return apply();
  };

  const ready = refresh();

  return {
    ready,
    refresh,
    current: () => (doc.documentElement.getAttribute('data-surface') === 'glass' ? 'glass' : 'solid'),
    dispose: () => {
      disposed = true;
      for (const unsub of unsubs) unsub();
    },
  };
}
