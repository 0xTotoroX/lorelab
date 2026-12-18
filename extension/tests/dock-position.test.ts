import { afterEach, expect, it, vi } from 'vitest';
import { initDockGaze, initDockPosition } from '../shared/dock-position';
import markup from '../shared/page-dock.html?raw';

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

it('follows the mouse beyond the collapsed dock without opening it and stops on drag, blur or reduced motion', () => {
  document.body.innerHTML = markup;
  const dock = document.querySelector<HTMLElement>('#floating-dock')!;
  const trigger = dock.querySelector<HTMLElement>('#dock-trigger')!;
  dock.dataset.edge = 'right';
  const [left, right] = dock.querySelectorAll<HTMLElement>('.eye');
  vi.spyOn(left, 'getBoundingClientRect').mockReturnValue(new DOMRect(372, 94, 10, 12));
  vi.spyOn(right, 'getBoundingClientRect').mockReturnValue(new DOMRect(386, 94, 10, 12));
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  vi.spyOn(window, 'matchMedia').mockReturnValue(reduced);
  const frames: FrameRequestCallback[] = [];
  const raf = vi.spyOn(window, 'requestAnimationFrame').mockImplementation(cb => frames.push(cb));
  const lifetime = new AbortController();
  const move = (y: number, type = 'mouse') => document.body.dispatchEvent(new PointerEvent('pointermove',
    { clientX: 300, clientY: y, pointerType: type, bubbles: true }));
  const look = () => trigger.style.getPropertyValue('--look');
  try {
    initDockGaze(dock, lifetime.signal);
    move(180);
    move(16);
    expect(raf).toHaveBeenCalledOnce();
    frames.shift()!(0);
    expect(look()).toBe('-1.8px -1.8px');
    move(184);
    frames.shift()!(1);
    expect(look()).toBe('-1.8px 1.8px');
    expect(left.getBoundingClientRect).toHaveBeenCalledOnce();
    expect(right.getBoundingClientRect).toHaveBeenCalledOnce();
    window.dispatchEvent(new Event('resize'));
    frames.shift()!(2);
    expect(left.getBoundingClientRect).toHaveBeenCalledTimes(2);
    expect(dock.dataset.expanded).toBe('false');
    window.dispatchEvent(new Event('blur'));
    expect(look()).toBe('');
    dock.dataset.dragging = 'true';
    move(30);
    delete dock.dataset.dragging;
    move(30, 'touch');
    Object.defineProperty(reduced, 'matches', { value: true });
    reduced.dispatchEvent(new Event('change'));
    move(40);
    expect(frames).toHaveLength(0);
    expect(look()).toBe('');
  } finally {
    lifetime.abort();
  }
});

it('uses a closed, untranslated top layer and restores it when re-enabled on this site', async () => {
  vi.stubGlobal('defineContentScript', (script: unknown) => script);
  const listeners = () => ({ addListener: vi.fn(), removeListener: vi.fn() });
  const onChanged = listeners();
  const get = vi.fn().mockResolvedValue({});
  vi.stubGlobal('chrome', {
    storage: { local: { get }, onChanged },
    runtime: {
      id: 'lorelab', getURL: (path: string) => 'chrome-extension://lorelab/' + path,
      sendMessage: vi.fn().mockResolvedValue({}), onConnect: listeners(), onMessage: listeners(),
    },
  });
  const show = vi.fn();
  const original = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'showPopover');
  Object.defineProperty(HTMLElement.prototype, 'showPopover', { configurable: true, value: show });
  const invalidate = vi.fn<(cleanup: () => void) => void>();
  try {
    const { default: script } = await import('../entrypoints/page-dock.content');
    await script.main({ isValid: true, addEventListener: vi.fn(), onInvalidated: invalidate } as unknown as
      import('wxt/utils/content-script-context').ContentScriptContext);
    const host = document.querySelector<HTMLElement>('lorelab-page-dock')!;
    expect(host.shadowRoot).toBeNull();
    expect(host.translate).toBe(false);
    expect(host.classList.contains('notranslate')).toBe(true);
    expect(show).toHaveBeenCalledOnce();
    expect(show.mock.contexts[0]).toHaveProperty('popover', 'manual');
    const site = get.mock.calls[0][0];
    const change = (hidden: boolean) => onChanged.addListener.mock.calls.forEach(([fn]) =>
      fn({ [site]: { newValue: hidden } }, 'local'));
    change(true);
    expect(host.isConnected).toBe(false);
    change(false);
    expect(host.isConnected).toBe(true);
    expect(show).toHaveBeenCalledTimes(2);
  } finally {
    invalidate.mock.calls[0]?.[0]();
    if (original) Object.defineProperty(HTMLElement.prototype, 'showPopover', original);
    else Reflect.deleteProperty(HTMLElement.prototype, 'showPopover');
  }
});

it('places the drops before the first hover and follows the menu on resize', async () => {
  vi.stubGlobal('chrome', {
    storage: {
      local: { get: async () => ({ lorelabSummaryPosition: { x: 1, y: .25 } }) },
      onChanged: { addListener: vi.fn(), removeListener: vi.fn() },
    },
  });
  document.body.innerHTML = markup;
  const dock = document.querySelector<HTMLElement>('#floating-dock')!;
  const bar = dock.querySelector<HTMLElement>('#dock-bar')!;
  const commands = bar.querySelector<HTMLElement>('.dock-commands')!;
  Object.defineProperty(dock.querySelector('#dock-trigger'), 'offsetWidth', { value: 48 });
  Object.defineProperties(bar, {
    offsetWidth: { value: 48 },
    offsetHeight: { get: () => Math.min(104, parseFloat(bar.style.maxHeight)) },
  });
  Object.defineProperties(commands, {
    scrollHeight: { value: 116 },
    clientHeight: { get: () => bar.offsetHeight + 12 },
  });

  const lifetime = new AbortController();
  try {
    vi.stubGlobal('innerHeight', 800);
    initDockPosition(dock, vi.fn(), lifetime.signal);
    await Promise.resolve();
    expect(dock.dataset).toMatchObject({ expanded: 'false', edge: 'right', direction: 'up' });
    expect(bar.style.top).toBe('-112px');

    dock.dataset.expanded = 'true';
    vi.stubGlobal('innerHeight', 360);
    window.dispatchEvent(new Event('resize'));
    expect(dock.dataset.direction).toBe('down');
    expect(bar.style.top).toBe('56px');

    vi.stubGlobal('innerHeight', 180);
    window.dispatchEvent(new Event('resize'));
    expect(dock.dataset.direction).toBe('scroll');
    expect(bar.offsetHeight).toBeLessThan(104);
  } finally {
    lifetime.abort();
  }
});
