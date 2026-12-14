import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { buildYouTubeSummaryPrompt } from '../shared/prompt';
import {
  findGeminiEditor,
  findGeminiSendButton,
  insertPromptIntoEditor,
  isButtonActionable,
  isSummaryWrite,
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
  const send = () => sendSummaryPrompt(document, editor, prompt, () => true);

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

  it('uses an exact restored prompt once without writing', async () => {
    const input = vi.fn();
    editor.addEventListener('input', input);
    const result = send();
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

  it('replaces a different restored prompt entirely and never appends the previous draft', async () => {
    expect(matchesPrompt(editor, prompt.replace('abcDEF12345', 'xyzDEF12345'))).toBe(false);
    expect(matchesPrompt(editor, prompt.replace('\n\n', '\n'))).toBe(false);
    expect(matchesPrompt(editor, prompt.replace('核心洞察', '核心 洞察'))).toBe(false);
    editor.append('我的旧草稿');
    const result = send();
    expect(editor.textContent).toBe('');
    await vi.advanceTimersByTimeAsync(1);
    expect(matchesPrompt(editor, prompt)).toBe(true);
    await vi.runAllTimersAsync();
    expect((await result).ok).toBe(true);
    expect(click).toHaveBeenCalledOnce();
  });

  it('writes 945 plain-text paragraphs atomically and distinguishes actual edits', async () => {
    const content = Array.from({ length: 945 }, (_, n) =>
      n % 7 === 0 ? '' : '  这是虚构记录 ' + n + ' <b> 保持原样 & 不使用 HTML').join('\n');
    const events: boolean[] = [];
    editor.replaceChildren();
    editor.addEventListener('input', e => events.push(isSummaryWrite(e.target)));
    const result = sendSummaryPrompt(document, editor, content, () => true);
    expect(events).toEqual([true]);
    expect(editor.children).toHaveLength(945);
    expect(editor.querySelector('b')).toBeNull();
    expect(matchesPrompt(editor, content)).toBe(true);
    editor.dispatchEvent(new Event('input'));
    expect(events).toEqual([true, false]);
    await vi.runAllTimersAsync();
    expect((await result).ok).toBe(true);
    expect(click).toHaveBeenCalledOnce();
  });

  it.each(['retained', 'empty', 'different'])('rechecks a re-created editor with %s contents', async kind => {
    const result = send();
    const replacement = editor.cloneNode(kind === 'retained') as HTMLElement;
    if (kind === 'different') replacement.textContent = '新输入的内容';
    editor.replaceWith(replacement);
    editor = replacement;
    await vi.runAllTimersAsync();
    if (kind === 'different') {
      expect(await result).toMatchObject({ ok: false, reason: expect.stringContaining('新输入框') });
      expect(editor.textContent).toBe('新输入的内容');
      expect(click).not.toHaveBeenCalled();
    } else {
      expect(await result).toEqual({ ok: true });
      expect(click).toHaveBeenCalledOnce();
    }
  });

  it('does not confuse a cancelled job or manual input with a new conversation', async () => {
    let status: boolean | string = true;
    const result = sendSummaryPrompt(document, editor, prompt, () => status);
    status = '准备期间检测到新输入，已保留，未发送。';
    await vi.runAllTimersAsync();
    expect(await result).toEqual({ ok: false, reason: status });
    expect(click).not.toHaveBeenCalled();
  });

  it('keeps typing that starts between clearing and filling the editor', async () => {
    editor.textContent = '旧内容';
    const result = send();
    editor.textContent = '刚输入的问题';
    await vi.runAllTimersAsync();
    expect((await result).ok).toBe(false);
    expect(editor.textContent).toBe('刚输入的问题');
    expect(click).not.toHaveBeenCalled();
  });

  it.each(['exact', 'redirected', 'edited', 'nested'])('checks an %s auto-link in the rebuilt editor', async kind => {
    const url = 'https://www.bilibili.com/video/BV1C3tAegE3u';
    const content = '请总结\n' + JSON.stringify({ url, transcript: '这是一段测试字幕' });
    editor.replaceChildren();
    const result = sendSummaryPrompt(document, editor, content, () => true);
    const replacement = editor.cloneNode(true) as HTMLElement;
    const line = replacement.lastElementChild!;
    const [before, after] = line.textContent!.split(url);
    const link = document.createElement('a');
    link.href = kind === 'redirected' ? 'https://example.org/' : url;
    link.textContent = kind === 'edited' ? url + '?p=2' : url;
    if (kind === 'nested') link.append(document.createElement('span'));
    line.replaceChildren(before, link, after);
    editor.replaceWith(replacement);
    editor = replacement;
    await vi.runAllTimersAsync();
    expect((await result).ok).toBe(kind === 'exact');
    expect(click).toHaveBeenCalledTimes(kind === 'exact' ? 1 : 0);
  });

  it('does not click when the side panel declines a late send request', async () => {
    const confirm = vi.fn().mockResolvedValue(false);
    const result = sendSummaryPrompt(document, editor, prompt, () => true, confirm);
    await vi.runAllTimersAsync();
    expect(await result).toMatchObject({ ok: false, reason: expect.stringContaining('取消') });
    expect(confirm).toHaveBeenCalledOnce();
    expect(click).not.toHaveBeenCalled();
  });

  it('only removes attachments from the current editor using their own remove controls', async () => {
    const preview = document.createElement('uploader-file-preview');
    const remove = document.createElement('button');
    remove.setAttribute('aria-label', '移除文件');
    remove.onclick = () => preview.remove();
    preview.append(remove);
    editor.parentElement!.append(preview);
    const other = preview.cloneNode(true) as HTMLElement;
    const unrelated = vi.fn();
    other.querySelector('button')!.onclick = unrelated;
    document.body.prepend(other);
    const result = send();
    await vi.runAllTimersAsync();
    expect((await result).ok).toBe(true);
    expect(preview.isConnected).toBe(false);
    expect(unrelated).not.toHaveBeenCalled();
    expect(click).toHaveBeenCalledOnce();
  });

  it('does not include an attachment that cannot be removed', async () => {
    editor.parentElement!.append(document.createElement('file-preview'));
    const result = send();
    await vi.runAllTimersAsync();
    expect(await result).toMatchObject({ ok: false, retryFresh: true });
    expect(click).not.toHaveBeenCalled();
  });

  it('does not touch a draft when preparation was cancelled or has no valid material', async () => {
    editor.textContent = '手写问题';
    expect((await sendSummaryPrompt(document, editor, prompt, () => false)).ok).toBe(false);
    expect((await sendSummaryPrompt(document, editor, '', () => true)).ok).toBe(false);
    expect(editor.textContent).toBe('手写问题');
    expect(click).not.toHaveBeenCalled();
  });

  it('ignores hidden editors, feedback and other composers when choosing the send button', () => {
    const hidden = document.createElement('div');
    hidden.hidden = true;
    hidden.innerHTML = '<rich-textarea><div class="ql-editor" contenteditable="true"></div></rich-textarea>';
    const other = document.createElement('button');
    other.setAttribute('aria-label', '发送');
    document.body.prepend(hidden, other);
    expect(findGeminiEditor(document)).toBe(editor);
    expect(findGeminiSendButton(document)).toBe(document.querySelector('input-container button'));
    document.querySelector('input-container button')!.setAttribute('aria-label', '发送反馈');
    expect(findGeminiSendButton(document)).toBeNull();
  });

  it('does not fall back to Enter when the actual send button is disabled', async () => {
    document.querySelector('button')!.disabled = true;
    const enter = vi.fn();
    editor.addEventListener('keydown', enter);
    const result = send();
    await vi.runAllTimersAsync();
    expect(await result).toMatchObject({ ok: false, reason: expect.stringContaining('按钮') });
    expect(enter).not.toHaveBeenCalled();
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
    const result = send();
    if (change === 'draft') editor.firstElementChild!.append(' ');
    if (change === 'route') history.replaceState(null, '', '/app/100');
    if (change === 'attachment') editor.parentElement!.append(document.createElement('file-preview'));
    await vi.runAllTimersAsync();
    expect((await result).ok).toBe(false);
    expect(click).not.toHaveBeenCalled();
  });
});
