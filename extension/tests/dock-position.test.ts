import { afterEach, expect, it, vi } from 'vitest';
import { initDockPosition } from '../shared/dock-position';
import markup from '../shared/page-dock.html?raw';

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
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
