// @vitest-environment-options {"url":"https://www.youtube.com/"}

import { afterEach, expect, it, vi } from 'vitest';
import type { ContentScriptContext } from 'wxt/utils/content-script-context';

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  history.replaceState(null, '', '/');
});

it('moves the hovered cover control into the inline preview and restores it when the preview closes', async () => {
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
    <ytd-video-preview>
      <a class="ytdVideoPreviewMediaContainerLink" href="/watch?v=fNk_zzaMoSs"></a>
    </ytd-video-preview>
  `;
  const addEventListener = vi.fn<(_target: Window, _type: string, handler: () => void) => void>();
  const onInvalidated = vi.fn<(cleanup: () => void) => void>();
  const context = { addEventListener, onInvalidated, isInvalid: false };
  await script.main(context as unknown as ContentScriptContext);
  try {
    const button = '[data-lorelab-card-summary]';
    expect(document.querySelectorAll(button)).toHaveLength(2);
    expect(document.querySelector(`#home-card > ${button}`)?.closest('a')).toBeNull();
    expect(document.querySelector(`ytd-thumbnail > ${button}`)).not.toBeNull();
    expect(document.querySelector(`ytd-ad-slot-renderer ${button}`)).toBeNull();

    const homeButton = document.querySelector(`#home-card > ${button}`);
    const lookupPreview = () => document.querySelector(`ytd-video-preview > ${button}`);
    const preview = document.querySelector('ytd-video-preview')!;
    const active = 'ytdVideoPreviewActive';
    preview.classList.add(active);
    await vi.waitFor(() => expect(lookupPreview()).toBe(homeButton));
    expect(document.querySelectorAll(button)).toHaveLength(2);

    const secondButton = document.querySelector(`ytd-thumbnail > ${button}`);
    preview.querySelector('a')!.href = '/watch?v=jNQXAC9IVRw';
    await vi.waitFor(() => expect(lookupPreview()).toBe(secondButton));
    expect(document.querySelector(`#home-card > ${button}`)).toBe(homeButton);

    preview.classList.remove(active);
    await vi.waitFor(() => expect(lookupPreview()).toBeNull());
    expect(document.querySelector(`ytd-thumbnail > ${button}`)).toBe(secondButton);

    history.pushState(null, '', '/watch?v=fNk_zzaMoSs');
    addEventListener.mock.calls.find(([, type]) => type === 'wxt:locationchange')?.[2]();
    expect(document.querySelector(button)).toBeNull();

    // An old tab can navigate back to the feed after the extension has reloaded.
    context.isInvalid = true;
    history.pushState(null, '', '/');
    addEventListener.mock.calls.find(([, type]) => type === 'wxt:locationchange')?.[2]();
    expect(document.querySelector(button)).toBeNull();
  } finally {
    onInvalidated.mock.calls[0]?.[0]();
  }
});
