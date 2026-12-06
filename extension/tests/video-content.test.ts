// @vitest-environment-options {"url":"https://www.bilibili.com/video/BV1SqsqezEA2/?p=2"}

import { afterEach, expect, it, vi } from 'vitest';
import type { ContentScriptContext } from 'wxt/utils/content-script-context';

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

it('adds one Bilibili button without modifying the player or its episode list', async () => {
  vi.stubGlobal('defineContentScript', (script: unknown) => script);
  vi.stubGlobal('chrome', {
    runtime: {
      getURL: (path: string) => `chrome-extension://lorelab${path}`,
      sendMessage: vi.fn().mockResolvedValue({ ok: true }),
    },
  });
  const { default: script } = await import('../entrypoints/video.content');
  document.body.innerHTML = `
    <main id="app">
      <div class="video-toolbar-left-main"><button>Like</button></div>
      <div class="video-pod"><button>Part 3</button></div>
    </main>
  `;
  const player = document.querySelector('#app')!;
  const original = player.innerHTML;
  const invalidate = vi.fn<(cleanup: () => void) => void>();
  const context = { addEventListener: vi.fn(), onInvalidated: invalidate };

  await script.main(context as unknown as ContentScriptContext);
  try {
    expect(player.innerHTML).toBe(original);
    const buttons = document.querySelectorAll('button[data-lorelab-video-summary]');
    expect(buttons).toHaveLength(1);
    expect(buttons[0].parentElement).toBe(document.body);
    expect(buttons[0].hasAttribute('data-lorelab-player-entry')).toBe(true);
  } finally {
    invalidate.mock.calls[0]?.[0]();
  }
});
