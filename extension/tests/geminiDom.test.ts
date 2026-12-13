import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { buildYouTubeSummaryPrompt } from '../shared/prompt';
import {
  findGeminiEditor,
  findGeminiSendButton,
  insertPromptIntoEditor,
  isButtonActionable,
  matchesPrompt,
  sendSummaryPrompt,
  triggerSend,
  waitForGeminiEditor,
} from '../shared/geminiDom';

describe('geminiDom helpers', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
  });

  it('finds rich-textarea ql-editor and skips ql-clipboard', () => {
    const rich = document.createElement('rich-textarea');
    const clipboard = document.createElement('div');
    clipboard.className = 'ql-clipboard';
    clipboard.setAttribute('contenteditable', 'true');

    const editor = document.createElement('div');
    editor.className = 'ql-editor textarea new-input-ui';
    editor.setAttribute('role', 'textbox');
    editor.setAttribute('contenteditable', 'true');
    editor.setAttribute('aria-label', '为 Gemini 输入提示');

    rich.append(clipboard, editor);
    document.body.appendChild(rich);

    expect(findGeminiEditor(document)).toBe(editor);
  });

  it('waits for the application shell when the input loads first', async () => {
    document.body.innerHTML = '<rich-textarea><div contenteditable="true"></div></rich-textarea>';
    const ready = vi.fn();
    const result = waitForGeminiEditor(document, 1000).then(ready);
    await Promise.resolve();
    expect(ready).not.toHaveBeenCalled();
    document.body.append(document.createElement('bard-mode-switcher'));
    await result;
    expect(ready).toHaveBeenCalledWith(findGeminiEditor(document));
  });

  it('finds Chinese and English send buttons and validates disabled states', () => {
    const wrapper = document.createElement('div');
    wrapper.className = 'send-button has-input submit';
    const zhBtn = document.createElement('button');
    zhBtn.setAttribute('aria-label', '发送');
    wrapper.appendChild(zhBtn);
    document.body.appendChild(wrapper);

    expect(findGeminiSendButton(document)).toBe(zhBtn);
    expect(isButtonActionable(zhBtn)).toBe(true);

    zhBtn.disabled = true;
    expect(isButtonActionable(zhBtn)).toBe(false);

    document.body.innerHTML = '';
    const enBtn = document.createElement('button');
    enBtn.setAttribute('aria-label', 'Send message');
    enBtn.setAttribute('aria-disabled', 'true');
    document.body.appendChild(enBtn);

    expect(findGeminiSendButton(document)).toBeNull();
    expect(isButtonActionable(enBtn)).toBe(false);
  });

  it('inserts prompt into editor and triggers input event without innerHTML', () => {
    const rich = document.createElement('rich-textarea');
    const editor = document.createElement('div');
    editor.className = 'ql-editor';
    editor.setAttribute('contenteditable', 'true');
    rich.appendChild(editor);
    document.body.appendChild(rich);

    const onInput = vi.fn();
    editor.addEventListener('input', onInput);

    const ok = insertPromptIntoEditor(
      document,
      editor,
      '请总结这个视频：https://www.youtube.com/watch?v=d0QwHs3_mJo',
    );

    expect(ok).toBe(true);
    expect(editor.textContent).toContain(
      'https://www.youtube.com/watch?v=d0QwHs3_mJo',
    );
    expect(onInput).toHaveBeenCalledTimes(1);
  });

  it('waits for send button to become enabled and clicks it', async () => {
    const editor = document.createElement('div');
    editor.setAttribute('contenteditable', 'true');
    const wrapper = document.createElement('div');
    wrapper.className = 'send-button';
    const btn = document.createElement('button');
    btn.setAttribute('aria-label', '发送');
    btn.disabled = true;
    wrapper.appendChild(btn);
    document.body.append(editor, wrapper);

    editor.textContent = '请总结视频';
    const onClick = vi.fn(() => editor.replaceChildren());
    btn.addEventListener('click', onClick);

    setTimeout(() => {
      btn.disabled = false;
    }, 60);

    const res = await triggerSend(document, editor, 1000);
    expect(res.ok).toBe(true);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('falls back to Enter keydown on editor when send button is unavailable', async () => {
    const editor = document.createElement('div');
    editor.setAttribute('contenteditable', 'true');
    document.body.appendChild(editor);

    editor.textContent = '请总结视频';
    const keyEvents: string[] = [];
    editor.addEventListener('keydown', (e) => {
      keyEvents.push(e.key);
      editor.replaceChildren();
    });

    const res = await triggerSend(document, editor, 120);
    expect(res.ok).toBe(true);
    expect(keyEvents).toEqual(['Enter']);
  });

  it('reports an unconfirmed click without submitting the same prompt twice', async () => {
    vi.useFakeTimers();
    try {
      const editor = document.createElement('div');
      editor.textContent = '请总结视频';
      const button = document.createElement('button');
      button.setAttribute('aria-label', '发送');
      const clicked = vi.fn();
      button.addEventListener('click', clicked);
      document.body.append(editor, button);
      const result = triggerSend(document, editor);
      await vi.runAllTimersAsync();
      expect((await result).ok).toBe(false);
      expect(clicked).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });
});

it('leaves unsent text intact before preparing any automatic summary', () => {
  const editor = document.createElement('div');
  editor.textContent = '我的草稿';
  expect(insertPromptIntoEditor(document, editor, '新的总结')).toBe(false);
  expect(editor.textContent).toBe('我的草稿');
});

it('does not submit a prepared prompt after the source changed', async () => {
  const editor = document.createElement('div');
  editor.textContent = '待发送的总结';
  const button = document.createElement('button');
  button.setAttribute('aria-label', '发送');
  const clicked = vi.fn();
  button.addEventListener('click', clicked);
  document.body.replaceChildren(editor, button);
  const result = await triggerSend(document, editor, 100, () => false);
  expect(result).toMatchObject({ ok: false, reason: expect.stringContaining('页面已切换') });
  expect(clicked).not.toHaveBeenCalled();
});

describe('Gemini restores a draft into a new conversation', () => {
  const prompt = buildYouTubeSummaryPrompt('https://www.youtube.com/watch?v=abcDEF12345', '视频');
  let editor: HTMLElement;
  let click: ReturnType<typeof vi.fn>;
  const send = (resumeOnly = false) => sendSummaryPrompt(document, editor, prompt, resumeOnly, () => true);

  beforeEach(() => {
    vi.useFakeTimers();
    history.replaceState(null, '', '/u/1/app');
    document.body.innerHTML = '<input-container><rich-textarea><div class="ql-editor" contenteditable="true"></div></rich-textarea><button aria-label="发送"></button></input-container>';
    editor = document.querySelector('.ql-editor')!;
    for (const line of prompt.split('\n')) {
      const p = document.createElement('p');
      p.append(line || document.createElement('br'));
      editor.append(p);
    }
    click = vi.fn(() => editor.replaceChildren());
    document.querySelector('button')!.onclick = click;
  });

  afterEach(() => {
    vi.useRealTimers();
    history.replaceState(null, '', '/');
    document.body.replaceChildren();
  });

  it.each([false, true])('uses an exact restored prompt once without writing (already open %s)', async resumeOnly => {
    const input = vi.fn();
    editor.addEventListener('input', input);
    const result = send(resumeOnly);
    await vi.runAllTimersAsync();
    expect(await result).toEqual({ ok: true });
    expect(input).not.toHaveBeenCalled();
    expect(click).toHaveBeenCalledOnce();
  });

  it('also inserts and submits the requested prompt once in a blank editor', async () => {
    editor.replaceChildren();
    const result = send();
    await vi.runAllTimersAsync();
    expect(await result).toEqual({ ok: true });
    expect(click).toHaveBeenCalledOnce();
  });

  it('preserves user edits, whitespace, other video links and attachments', async () => {
    expect(matchesPrompt(editor, prompt.replace('abcDEF12345', 'xyzDEF12345'))).toBe(false);
    expect(matchesPrompt(editor, prompt.replace('\n\n', '\n'))).toBe(false);
    expect(matchesPrompt(editor, prompt.replace('核心洞察', '核心 洞察'))).toBe(false);
    const extra = document.createTextNode('我的补充');
    editor.appendChild(extra);
    expect((await send()).ok).toBe(false);
    expect(editor.lastChild).toBe(extra);
    extra.remove();
    editor.parentElement!.append(document.createElement('file-preview'));
    expect((await send(true)).ok).toBe(false);
    expect(matchesPrompt(editor, prompt)).toBe(true);
    expect(click).not.toHaveBeenCalled();
  });

  it('does not reinsert a draft that was cleared before checking it', async () => {
    editor.replaceChildren();
    expect((await send(true)).ok).toBe(false);
    expect(editor.textContent).toBe('');
    expect(click).not.toHaveBeenCalled();
  });

  it('does not send when a thread is already open or a previous message exists', async () => {
    history.replaceState(null, '', '/app/abc');
    expect((await send()).ok).toBe(false);
    history.replaceState(null, '', '/app');
    document.body.append(document.createElement('user-query'));
    expect((await send()).ok).toBe(false);
    expect(click).not.toHaveBeenCalled();
  });

  it.each(['draft', 'route', 'attachment'])('rechecks the %s immediately before clicking', async change => {
    const result = send(true);
    if (change === 'draft') editor.firstElementChild!.append(' ');
    if (change === 'route') history.replaceState(null, '', '/app/100');
    if (change === 'attachment') editor.parentElement!.append(document.createElement('file-preview'));
    await vi.runAllTimersAsync();
    expect((await result).ok).toBe(false);
    expect(click).not.toHaveBeenCalled();
  });
});
