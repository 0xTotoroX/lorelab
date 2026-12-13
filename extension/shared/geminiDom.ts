/**
 * [INPUT]: 依赖浏览器 DOM API（Document、MutationObserver、InputEvent、KeyboardEvent）
 * [OUTPUT]: 编辑器定位、已恢复草稿的逐段核对、安全写入和单次发送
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

// Quill 把每行放进单独的 p，空行用 <p><br></p>。整框 textContent 会丢掉分段。
export function matchesPrompt(editor: HTMLElement, prompt: string): boolean {
  if (!prompt.trim()) return false;
  const lines: string[] = [];
  for (const node of editor.childNodes) {
    if (node.nodeType === Node.TEXT_NODE) {
      if (editor.childNodes.length !== 1) return false;
    } else if (node instanceof HTMLParagraphElement) {
      if (node.childElementCount && !(node.firstElementChild?.tagName === 'BR'
          && node.childNodes.length === 1)) return false;
    } else return false;
    lines.push(node.textContent ?? '');
  }
  return lines.join('\n') === prompt.replace(/\r\n?/g, '\n');
}

export function hasAttachment(editor: HTMLElement): boolean {
  const composer = editor.closest('input-container') ?? editor;
  return !!composer.querySelector(
    'file-preview, uploader-file-preview, attachment-preview, [data-test-id="file-preview"], ' +
    'rich-textarea img, rich-textarea [contenteditable="false"]',
  ) || [...composer.querySelectorAll<HTMLInputElement>('input[type="file"]')].some(input => input.files?.length);
}

export function hasDraft(editor: HTMLElement | null): boolean {
  return !!editor && (!!editor.textContent?.trim() || hasAttachment(editor));
}

export function isNewGeminiChat(doc: Document): boolean {
  return /^\/(?:u\/\d+\/)?app\/?$/.test(doc.location.pathname)
    && !doc.querySelector('user-query, model-response');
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
  if (hasDraft(editor)) return false;
  editor.focus();
  if (hasDraft(editor)) return false;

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

/** 仅在用户发起总结时调用。已有内容只允许原样复用，绝不拼接、清空或覆盖。 */
export async function sendSummaryPrompt(
  doc: Document, editor: HTMLElement, prompt: string, resumeOnly: boolean, isCurrent: () => boolean,
): Promise<TriggerSendResult> {
  if (!isCurrent()) return { ok: false, reason: '页面已切换，未发送内容。' };
  if (!isNewGeminiChat(doc)) return { ok: false, reason: 'Gemini 已进入其他对话，未发送总结。请新建对话后重试。' };
  const restored = hasDraft(editor);
  if (resumeOnly && !restored) return { ok: false, reason: '草稿已清空，未重新填入或发送总结。' };
  if (restored) {
    if (hasAttachment(editor) || !matchesPrompt(editor, prompt)) {
      return { ok: false, reason: '输入框里有其他草稿或附件，已保留。请先处理草稿，再点总结。' };
    }
  } else if (!insertPromptIntoEditor(doc, editor, prompt)) {
    return { ok: false, reason: '写入提示词失败，请检查输入框。' };
  }
  return triggerSend(doc, editor, 3_000, () => isCurrent() && isNewGeminiChat(doc), restored ? prompt : undefined);
}

/**
 * 让编辑器先同步输入状态。只提交一次，等 Gemini 清空输入框再报告成功。
 */
export async function triggerSend(
  doc: Document,
  editor: HTMLElement,
  timeoutMs = 3_000,
  isCurrent: () => boolean = () => true,
  restoredPrompt?: string,
): Promise<TriggerSendResult> {
  const draft = editor.innerText ?? editor.textContent;
  if (!draft?.trim()) return { ok: false, reason: '输入框为空' };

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
  if (!editor.isConnected || hasAttachment(editor) || (editor.innerText ?? editor.textContent) !== draft ||
      (restoredPrompt !== undefined && !matchesPrompt(editor, restoredPrompt))) {
    return { ok: false, reason: '输入内容已变化，未发送总结。' };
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
