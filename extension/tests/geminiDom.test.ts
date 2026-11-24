import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  findGeminiEditor,
  findGeminiSendButton,
  insertPromptIntoEditor,
  isButtonActionable,
  triggerSend,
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

    expect(findGeminiSendButton(document)).toBe(enBtn);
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

    const onClick = vi.fn();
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

    const keyEvents: string[] = [];
    editor.addEventListener('keydown', (e) => {
      keyEvents.push(e.key);
    });

    const res = await triggerSend(document, editor, 120);
    expect(res.ok).toBe(true);
    expect(keyEvents).toEqual(['Enter']);
  });
});
