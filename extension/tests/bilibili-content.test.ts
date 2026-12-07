// @vitest-environment-options {"url":"https://www.bilibili.com/"}

import { afterEach, expect, it, vi } from 'vitest';
import type { ContentScriptContext } from 'wxt/utils/content-script-context';

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

it('adds one button beside each cover link without overriding native search-card positioning', async () => {
  vi.stubGlobal('defineContentScript', (script: unknown) => script);
  vi.stubGlobal('chrome', {
    runtime: {
      getURL: (path: string) => `chrome-extension://lorelab${path}`,
      sendMessage: vi.fn().mockResolvedValue({ ok: true }),
    },
  });
  const { default: script } = await import('../entrypoints/bilibili.content');
  document.body.innerHTML = `
    <style>.bili-video-card__wrap { position: absolute; }</style>
    <div class="bili-video-card__wrap">
      <a href="/video/BV1SqsqezEA2/"><div class="bili-video-card__image"></div></a>
      <a href="/video/BV1SqsqezEA2/"><h3>Title</h3></a>
    </div>
    <div id="bewly"></div>
  `;
  const shadow = document.querySelector('#bewly')!.attachShadow({ mode: 'open' });
  shadow.innerHTML = `
    <div class="video-card">
      <a href="/video/BV1xy4y1y7FJ"><div class="group/cover"></div><h3>Title</h3></a>
    </div>
  `;
  const invalidate = vi.fn<(cleanup: () => void) => void>();
  const addEventListener = vi.fn<(_target: Window, _type: string, handler: () => void) => void>();
  const context = { addEventListener, onInvalidated: invalidate };

  await script.main(context as unknown as ContentScriptContext);
  try {
    const selector = 'button[data-lorelab-card-summary]';
    expect(document.querySelectorAll(selector)).toHaveLength(1);
    expect(shadow.querySelectorAll(selector)).toHaveLength(1);
    expect(document.querySelector(selector)?.closest('a')).toBeNull();
    expect(shadow.querySelector(selector)?.closest('a')).toBeNull();
    expect(getComputedStyle(document.querySelector('.bili-video-card__wrap')!).position).toBe('absolute');
    expect(getComputedStyle(shadow.querySelector('.video-card')!).position).toBe('relative');

    history.pushState(null, '', '/video/BV1SqsqezEA2/?p=2');
    addEventListener.mock.calls.find(([, type]) => type === 'wxt:locationchange')?.[2]();
    expect(document.querySelector(selector)).toBeNull();
    expect(shadow.querySelector(selector)).toBeNull();
  } finally {
    invalidate.mock.calls[0]?.[0]();
    history.replaceState(null, '', '/');
  }
});
