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
  '.send-button button',
  'button.send-button',
  'div[class*="send-button"] button',
  'button[aria-label="发送"]',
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
  if (btn.getAttribute('aria-hidden') === 'true') {
    return false;
  }
  const wrapper = btn.closest('.send-button');
  if (wrapper && wrapper.getAttribute('aria-hidden') === 'true') {
    return false;
  }
  return true;
}

/**
 * 查找 Gemini 页面中的发送按钮（兼容中英文 aria-label 与容器包裹结构）。
 */
export function findGeminiSendButton(doc: Document): HTMLButtonElement | null {
  for (const selector of SEND_BUTTON_SELECTORS) {
    const matches = doc.querySelectorAll(selector);
    for (const el of matches) {
      if (el instanceof HTMLButtonElement) {
        return el;
      }
    }
  }
  return null;
}

/**
 * 等待 Gemini 输入框出现在 DOM 中。
 */
export function waitForGeminiEditor(
  doc: Document,
  timeoutMs = 10_000,
): Promise<HTMLElement | null> {
  const immediate = findGeminiEditor(doc);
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
      const found = findGeminiEditor(doc);
      if (found) {
        cleanup();
        resolve(found);
        return true;
      }
      if (Date.now() - start >= timeoutMs) {
        cleanup();
        resolve(null);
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
  editor.focus();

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

  const expectedPrefix = prompt.trim().slice(0, 16);
  const currentText = editor.textContent?.trim() ?? '';

  if (!insertedByExec || !currentText.includes(expectedPrefix)) {
    editor.textContent = '';
    editor.appendChild(doc.createTextNode(prompt));
  }

  dispatchInputEvents(editor, prompt);
  return (editor.textContent?.trim().length ?? 0) > 0;
}

/**
 * 等待发送按钮可用并触发提交；未找到按钮时回退至 Enter 键事件。
 */
export function triggerSend(
  doc: Document,
  editor: HTMLElement,
  timeoutMs = 3_000,
): Promise<TriggerSendResult> {
  const tryClick = (): boolean => {
    const btn = findGeminiSendButton(doc);
    if (btn && isButtonActionable(btn)) {
      btn.click();
      return true;
    }
    return false;
  };

  if (tryClick()) {
    return Promise.resolve({ ok: true });
  }

  return new Promise((resolve) => {
    const start = Date.now();
    const timer = setInterval(() => {
      if (tryClick()) {
        clearInterval(timer);
        resolve({ ok: true });
        return;
      }

      if (Date.now() - start >= timeoutMs) {
        clearInterval(timer);
        editor.focus();
        const enterInit: KeyboardEventInit = {
          key: 'Enter',
          code: 'Enter',
          bubbles: true,
          cancelable: true,
        };
        editor.dispatchEvent(new KeyboardEvent('keydown', enterInit));
        editor.dispatchEvent(new KeyboardEvent('keyup', enterInit));
        resolve({ ok: true });
      }
    }, 80);
  });
}
