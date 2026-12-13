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
