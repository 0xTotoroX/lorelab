/**
 * [INPUT]: 依赖浏览器 DOM API（Document、MutationObserver、InputEvent、KeyboardEvent）
 * [OUTPUT]: 导出 findGeminiEditor、findGeminiSendButton、isButtonActionable、waitForGeminiEditor、insertPromptIntoEditor、triggerSend
 * [POS]: extension/shared 的 Gemini 页面 DOM 适配层，被 gemini.content 调用并由单元测试直接覆盖
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

const EDITOR_SELECTORS = [
  'rich-textarea .ql-editor[contenteditable="true"]',
  'rich-textarea [role="textbox"][contenteditable="true"]',
  'div.ql-editor[contenteditable="true"]',
  'rich-textarea [contenteditable="true"]',
  '[role="textbox"][contenteditable="true"]',
];

const SEND_BUTTON_SELECTORS = [
  'button[aria-label="发送"]',
  'button[aria-label="Send" i]',
  'button[aria-label="Send message" i]',
  '.send-button.submit button',
  'button.send-button',
  '.send-button button',
  'div[class*="send-button"] button',
  'button[aria-label*="发送"]',
  'button[aria-label*="Send" i]',
  'button[data-testid="send-button"]',
  'button[aria-label*="Submit" i]',
];

export interface TriggerSendResult {
  ok: boolean;
  reason?: string;
}

function isEditorCandidate(el: Element): el is HTMLElement {
  if (!(el instanceof HTMLElement)) {
    return false;
  }
  if (el.classList.contains('ql-clipboard')) {
    return false;
  }
  if (el.getAttribute('aria-hidden') === 'true') {
    return false;
  }
  return true;
}

/**
 * 在 Gemini 文档中查找可编辑的提示词输入框，排除 Quill 隐藏剪贴板节点。
 */
export function findGeminiEditor(doc: Document): HTMLElement | null {
  for (const selector of EDITOR_SELECTORS) {
    const matches = doc.querySelectorAll(selector);
    for (const el of matches) {
      if (isEditorCandidate(el)) {
        return el;
      }
    }
  }
  return null;
}

/**
 * 判断按钮是否可见且未禁用。
 */
export function isButtonActionable(btn: HTMLElement): boolean {
  if (btn instanceof HTMLButtonElement && btn.disabled) {
    return false;
  }
  if (btn.getAttribute('aria-disabled') === 'true') {
    return false;
  }
  if (btn.closest('[hidden], [aria-hidden="true"], [inert]')) return false;
  if (/停止|stop|cancel/i.test(btn.getAttribute('aria-label') ?? '')) return false;
  return btn.checkVisibility?.({ checkOpacity: true, checkVisibilityCSS: true }) ?? true;
}

/**
 * 查找 Gemini 页面中的发送按钮（兼容中英文 aria-label 与容器包裹结构）。
 */
export function findGeminiSendButton(doc: Document): HTMLButtonElement | null {
  for (const selector of SEND_BUTTON_SELECTORS) {
    const matches = doc.querySelectorAll(selector);
    for (const el of matches) {
      if (el instanceof HTMLButtonElement && isButtonActionable(el)) {
        return el;
      }
    }
  }
  return null;
}

/**
 * 首次加载时编辑器比模型选择器和欢迎页早出现，此时点击发送会被忽略。
 */
export function waitForGeminiEditor(
  doc: Document,
  timeoutMs = 10_000,
): Promise<HTMLElement | null> {
  const readyEditor = () => doc.querySelector('bard-mode-switcher, h1, user-query, model-response')
    ? findGeminiEditor(doc) : null;
  const immediate = readyEditor();
  if (immediate) {
    return Promise.resolve(immediate);
  }

  return new Promise((resolve) => {
    const start = Date.now();
    let timer: ReturnType<typeof setInterval> | null = null;
    let observer: MutationObserver | null = null;

    const cleanup = () => {
      if (timer !== null) {
        clearInterval(timer);
        timer = null;
      }
      if (observer) {
        observer.disconnect();
        observer = null;
      }
    };

    const check = () => {
      const found = readyEditor();
      if (found) {
        cleanup();
        resolve(found);
        return true;
      }
      if (Date.now() - start >= timeoutMs) {
        cleanup();
        resolve(findGeminiEditor(doc));
        return true;
      }
      return false;
    };

    if (doc.body) {
      observer = new MutationObserver(() => {
        check();
      });
      observer.observe(doc.body, { childList: true, subtree: true });
    }

    timer = setInterval(check, 120);
  });
}

function dispatchInputEvents(editor: HTMLElement, prompt: string): void {
  if (typeof InputEvent === 'function') {
    editor.dispatchEvent(
      new InputEvent('input', {
        bubbles: true,
        cancelable: false,
        inputType: 'insertText',
        data: prompt,
      }),
    );
  } else {
    editor.dispatchEvent(new Event('input', { bubbles: true }));
  }
  editor.dispatchEvent(new Event('change', { bubbles: true }));
}

/**
 * 将提示词安全写入 Gemini 富文本编辑器（禁用 innerHTML，兼容 TrustedHTML）。
 */
export function insertPromptIntoEditor(
  doc: Document,
  editor: HTMLElement,
  prompt: string,
): boolean {
  if (editor.textContent?.trim()) return false;
  editor.focus();
  if (editor.textContent?.trim()) return false;

  const selection = doc.getSelection?.();
  if (selection) {
    const range = doc.createRange();
    range.selectNodeContents(editor);
    selection.removeAllRanges();
    selection.addRange(range);
  }

  let insertedByExec = false;
  if (typeof doc.execCommand === 'function') {
    try {
      insertedByExec = doc.execCommand('insertText', false, prompt);
    } catch {
      insertedByExec = false;
    }
  }

  if (!insertedByExec && !editor.textContent?.trim()) {
    editor.textContent = '';
    editor.appendChild(doc.createTextNode(prompt));
  }

  dispatchInputEvents(editor, prompt);
  return editor.textContent?.replace(/\s/g, '') === prompt.replace(/\s/g, '');
}

/**
 * 让编辑器先同步输入状态。只提交一次，等 Gemini 清空输入框再报告成功。
 */
export async function triggerSend(
  doc: Document,
  editor: HTMLElement,
  timeoutMs = 3_000,
  isCurrent: () => boolean = () => true,
): Promise<TriggerSendResult> {
  const draft = editor.textContent?.trim();
  if (!draft) return { ok: false, reason: '输入框为空' };

  const deadline = Date.now() + timeoutMs;
  let button: HTMLButtonElement | null;
  let previous: HTMLButtonElement | null = null;
  do {
    // 冷启动时输入框先出现，发送控件还在初始化和切换。等待加载完成且按钮稳定。
    await new Promise((resolve) => setTimeout(resolve, 150));
    button = findGeminiSendButton(doc);
    if (button && previous === button && doc.readyState === 'complete') break;
    previous = button;
  } while (Date.now() < deadline);

  if (!isCurrent()) return { ok: false, reason: '页面已切换，未发送内容。' };
  if (!editor.isConnected || editor.textContent?.replace(/\s/g, '') !== draft.replace(/\s/g, '')) {
    return { ok: false, reason: '输入内容已变化' };
  }
  if (button) {
    button.click();
  } else {
    editor.focus();
    const init = { key: 'Enter', code: 'Enter', bubbles: true, cancelable: true };
    editor.dispatchEvent(new KeyboardEvent('keydown', init));
    editor.dispatchEvent(new KeyboardEvent('keyup', init));
  }

  const confirmationDeadline = Date.now() + 3_000;
  do {
    const current = editor.isConnected ? editor : findGeminiEditor(doc);
    if (current && !current.textContent?.trim()) return { ok: true };
    await new Promise((resolve) => setTimeout(resolve, 100));
  } while (Date.now() < confirmationDeadline);
  return { ok: false, reason: '未确认发送，请检查 Gemini 输入框' };
}
