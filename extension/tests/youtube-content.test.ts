// @vitest-environment-options {"url":"https://www.youtube.com/"}

import { afterEach, expect, it, vi } from 'vitest';
import type { ContentScriptContext } from 'wxt/utils/content-script-context';

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  history.replaceState(null, '', '/');
});

it('places one control beside each regular thumbnail and omits ads and playback pages', async () => {
  vi.stubGlobal('defineContentScript', (script: unknown) => script);
  vi.stubGlobal('chrome', {
    runtime: {
      getURL: (path: string) => `chrome-extension://lorelab${path}`,
      sendMessage: vi.fn().mockResolvedValue({ ok: true }),
    },
  });
  const { default: script } = await import('../entrypoints/video.content');
  document.body.innerHTML = `
    <div id="home-card" class="ytLockupViewModelHost">
      <a class="ytLockupViewModelContentImage" href="/watch?v=fNk_zzaMoSs"></a>
      <a class="ytLockupMetadataViewModelTitle" href="/watch?v=fNk_zzaMoSs">Vectors</a>
    </div>
    <ytd-video-renderer>
      <ytd-thumbnail><a id="thumbnail" href="/watch?v=jNQXAC9IVRw"></a></ytd-thumbnail>
      <a id="video-title" href="/watch?v=jNQXAC9IVRw">Me at the zoo</a>
    </ytd-video-renderer>
    <ytd-ad-slot-renderer>
      <div class="ytLockupViewModelHost">
        <a class="ytLockupViewModelContentImage" href="/watch?v=fNk_zzaMoSs"></a>
      </div>
    </ytd-ad-slot-renderer>
  `;
  const addEventListener = vi.fn<(_target: Window, _type: string, handler: () => void) => void>();
  const onInvalidated = vi.fn<(cleanup: () => void) => void>();
  await script.main({ addEventListener, onInvalidated } as unknown as ContentScriptContext);
  try {
    const button = '[data-lorelab-card-summary]';
    expect(document.querySelectorAll(button)).toHaveLength(2);
    expect(document.querySelector(`#home-card > ${button}`)?.closest('a')).toBeNull();
    expect(document.querySelector(`ytd-thumbnail > ${button}`)).not.toBeNull();
    expect(document.querySelector(`ytd-ad-slot-renderer ${button}`)).toBeNull();

    history.pushState(null, '', '/watch?v=fNk_zzaMoSs');
    addEventListener.mock.calls.find(([, type]) => type === 'wxt:locationchange')?.[2]();
    expect(document.querySelector(button)).toBeNull();
  } finally {
    onInvalidated.mock.calls[0]?.[0]();
  }
});
