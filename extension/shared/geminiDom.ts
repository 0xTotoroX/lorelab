/**
 * [INPUT]: 依赖浏览器 DOM API（Document、MutationObserver、InputEvent、KeyboardEvent）
 * [OUTPUT]: 定位 Quill / Lexical 输入框、写入总结或追加引用，复核文字和自动链接后只提交一次
 * [POS]: extension/shared 的 Gemini 页面 DOM 适配层，被 gemini.content 调用并由单元测试直接覆盖
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

const EDITOR_SELECTORS = [
  'form [data-test-id="prompt-input"][role="textbox"][contenteditable="true"]',
  'rich-textarea .ql-editor[contenteditable="true"]',
  'rich-textarea [role="textbox"][contenteditable="true"]',
  'div.ql-editor[contenteditable="true"]',
  'rich-textarea [contenteditable="true"]',
  'input-container [role="textbox"][contenteditable="true"]',
];

const SEND_BUTTON_SELECTORS = [
  'button[aria-label="发送"]',
  'button[aria-label="Send" i]',
  'button[aria-label="Send message" i]',
  '.send-button.submit button',
  'button.send-button',
  '.send-button button',
  'div[class*="send-button"] button',
  'button[aria-label="发送消息"]',
  'button[aria-label="发送提示"]',
  'button[aria-label="Send prompt" i]',
  'button[data-test-id="send-button"]',
  'button[data-testid="send-button"]',
];

export interface TriggerSendResult {
  ok: boolean;
  reason?: string;
  retryFresh?: boolean;
}

type SendCheck = () => boolean | string;
function stopReason(check: SendCheck) {
  const result = check();
  if (typeof result === 'string') return result;
  return result ? undefined : '页面已切换，未发送内容。';
}

// 只屏蔽扩展同步写入期间由编辑器派生的输入事件。等待期间的真实编辑照常取消。
const writing = new WeakSet<HTMLElement>();
export function isSummaryWrite(target: EventTarget | null) {
  return target instanceof HTMLElement && writing.has(target);
}

function isEditorCandidate(el: Element): el is HTMLElement {
  if (!(el instanceof HTMLElement)) {
    return false;
  }
  if (el.classList.contains('ql-clipboard')) {
    return false;
  }
  if (el.closest('[hidden], [inert], [aria-hidden="true"], [aria-disabled="true"]')) {
    return false;
  }
  return el.checkVisibility?.({ checkVisibilityCSS: true, checkOpacity: true }) ?? true;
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

// 两版编辑器都用 p 分段，空行用 <p><br></p>。整框 textContent 会丢掉分段。
function plainText(editor: HTMLElement): string | undefined {
  const lines: string[] = [];
  for (const node of editor.childNodes) {
    if (node.nodeType === Node.TEXT_NODE) {
      if (editor.childNodes.length !== 1) return;
    } else if (node instanceof HTMLParagraphElement) {
      for (const child of node.children) {
        if (child.tagName === 'BR' && node.childNodes.length === 1) continue;
        if (editor.dataset.lexicalEditor === 'true' && child.matches('span[data-lexical-text="true"]')
            && !child.childElementCount) continue;
        // Gemini 会把网址变成链接。只接受地址与原文字面一致的纯文本链接。
        if (!(child instanceof HTMLAnchorElement) || child.childElementCount ||
            !/^https?:\/\//i.test(child.textContent ?? '') || child.getAttribute('href') !== child.textContent) return;
      }
    } else return;
    lines.push(node.textContent ?? '');
  }
  return lines.join('\n');
}

export function matchesPrompt(editor: HTMLElement, prompt: string): boolean {
  return !!prompt.trim() && plainText(editor) === prompt.replace(/\r\n?/g, '\n');
}

const previews = 'file-preview, uploader-file-preview, attachment-preview, [data-test-id="file-preview"]';

function composerFor(editor: HTMLElement) {
  return editor.closest('input-container, form') ?? editor.closest('input-area-v2, rich-textarea') ?? editor;
}

export function hasAttachment(editor: HTMLElement): boolean {
  const composer = composerFor(editor);
  return !!composer.querySelector(previews) || !!editor.querySelector('img, [contenteditable="false"]')
    || [...composer.querySelectorAll<HTMLInputElement>('input[type="file"]')].some(input => input.files?.length);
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
  if (/停止|取消|语音|反馈|stop|cancel|microphone|voice|feedback/i.test(btn.getAttribute('aria-label') ?? '')) return false;
  return btn.checkVisibility?.({ checkOpacity: true, checkVisibilityCSS: true }) ?? true;
}

/**
 * 查找 Gemini 页面中的发送按钮（兼容中英文 aria-label 与容器包裹结构）。
 */
export function findGeminiSendButton(doc: Document, editor = findGeminiEditor(doc)): HTMLButtonElement | null {
  const scope = editor?.closest('input-area-v2, input-container, form') ?? doc;
  for (const selector of SEND_BUTTON_SELECTORS) {
    const matches = scope.querySelectorAll(selector);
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
  const readyEditor = () => doc.querySelector('bard-mode-switcher, [data-test-id="bard-mode-menu-button"], h1, user-query, model-response, input-area-v2 .children-ready')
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
        inputType: prompt ? 'insertText' : 'deleteContentBackward',
        data: prompt || null,
      }),
    );
  } else {
    editor.dispatchEvent(new Event('input', { bubbles: true }));
  }
  editor.dispatchEvent(new Event('change', { bubbles: true }));
}

// Lexical 自己管理编辑状态。只派发纯文本粘贴，不读写系统剪贴板，也不直接修改它的 DOM。
function pasteLexical(editor: HTMLElement, text: string, append: boolean) {
  const selection = editor.ownerDocument.getSelection();
  if (!selection) return false;
  const data = new DataTransfer();
  data.setData('text/plain', text);
  selection.selectAllChildren(editor);
  if (append) selection.collapseToEnd();
  // 浏览器稍后才通知选区变化。先让 Lexical 同步光标，避免把引用粘进问题中间。
  editor.ownerDocument.dispatchEvent(new Event('selectionchange'));
  editor.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }));
  return true;
}

export function appendLexicalReference(editor: HTMLElement, text: string) {
  const original = plainText(editor);
  if (!original?.trim() || !text.trim()) return false;
  const extra = '\n\n' + text;
  if (original.endsWith(extra)) return true;
  return pasteLexical(editor, extra, true) && matchesPrompt(editor, original + extra);
}

// 多行 insertText 会让 Quill 逐段触发 input。一次装入纯文本段落，保留空行和缩进。
function replaceEditorText(doc: Document, editor: HTMLElement, prompt: string) {
  if (editor.dataset.lexicalEditor === 'true') {
    writing.add(editor);
    try {
      return pasteLexical(editor, prompt, false) && matchesPrompt(editor, prompt);
    } finally {
      writing.delete(editor);
    }
  }
  const fragment = doc.createDocumentFragment();
  for (const line of prompt.split(/\r\n?|\n/)) {
    const paragraph = doc.createElement('p');
    paragraph.append(line || doc.createElement('br'));
    fragment.appendChild(paragraph);
  }
  writing.add(editor);
  try {
    editor.replaceChildren(fragment);
    const selection = doc.getSelection?.();
    if (selection) {
      const range = doc.createRange();
      range.selectNodeContents(editor);
      range.collapse(false);
      selection.removeAllRanges();
      selection.addRange(range);
    }
    dispatchInputEvents(editor, prompt);
    return prompt ? matchesPrompt(editor, prompt) : !editor.textContent;
  } finally {
    writing.delete(editor);
  }
}

/** 普通写入不能覆盖输入框里已有的草稿。 */
export function insertPromptIntoEditor(
  doc: Document,
  editor: HTMLElement,
  prompt: string,
): boolean {
  if (hasDraft(editor)) return false;
  editor.focus();
  if (hasDraft(editor)) return false;

  return replaceEditorText(doc, editor, prompt);
}

// 附件只操作当前编辑区预览上的移除按钮。不能确认移除时绝不连同旧附件提交。
async function removeAttachments(editor: HTMLElement, current: () => boolean) {
  const composer = composerFor(editor);
  for (const preview of composer.querySelectorAll(previews)) {
    if (!current()) return false;
    const remove = preview.querySelector<HTMLButtonElement>(
      'button[aria-label^="移除"], button[aria-label^="Remove" i], button[data-test-id="remove-file-button"]',
    );
    if (remove && isButtonActionable(remove)) remove.click();
  }
  for (let i = 0; i < 15 && current() && hasAttachment(editor); i++) {
    await new Promise(resolve => setTimeout(resolve, 80));
  }
  return !hasAttachment(editor);
}

/** 只有主动发起的新总结进入此路径。自由聊天、引用、恢复已有结果均不清理。 */
export async function sendSummaryPrompt(
  doc: Document, editor: HTMLElement, prompt: string, isCurrent: SendCheck,
  confirm?: () => Promise<boolean>,
): Promise<TriggerSendResult> {
  const stopped = stopReason(isCurrent);
  if (stopped || !prompt.trim()) return { ok: false, reason: stopped || '总结内容为空，未发送。' };
  if (!isNewGeminiChat(doc)) return { ok: false, retryFresh: true, reason: '未能打开 Gemini 新对话，未发送总结。' };
  const current = () => !stopReason(isCurrent) && isNewGeminiChat(doc) && editor.isConnected;
  if (!editor.isConnected || !isEditorCandidate(editor)) {
    return { ok: false, retryFresh: true, reason: '输入框已切换，未发送总结。' };
  }
  const restored = !hasAttachment(editor) && matchesPrompt(editor, prompt);
  if (!restored) {
    editor.focus();
    if (editor.dataset.lexicalEditor !== 'true' && (editor.textContent || editor.querySelector('img, [contenteditable="false"]'))) {
      // 给 Quill 一轮处理删除的机会，避免对两篇长文直接求差异，长时间阻塞发送。
      replaceEditorText(doc, editor, '');
      await new Promise(resolve => setTimeout(resolve, 0));
      const cancelled = stopReason(isCurrent);
      if (cancelled) return { ok: false, reason: cancelled };
      if (!isNewGeminiChat(doc)) return { ok: false, reason: 'Gemini 已切换对话，未发送。' };
      if (!editor.isConnected) {
        const next = findGeminiEditor(doc);
        if (!next) return { ok: false, retryFresh: true, reason: '输入框重新加载失败，未发送。' };
        editor = next;
      }
      if (editor.textContent?.trim()) return { ok: false, reason: '清理后出现新输入，已保留，未发送。' };
    }
    if (hasAttachment(editor) && !await removeAttachments(editor, current)) {
      return { ok: false, retryFresh: current(), reason: stopReason(isCurrent) || '无法确认旧附件已移除，未发送。请在 Gemini 对话中检查附件。' };
    }
    editor.focus();
    if (!current()) return { ok: false, reason: stopReason(isCurrent) || 'Gemini 已切换对话或编辑器，未发送。' };
    if (!replaceEditorText(doc, editor, prompt)) {
      return { ok: false, retryFresh: current(), reason: '总结内容未能完整写入，未发送。请检查输入框。' };
    }
  }
  return triggerSend(doc, editor, 4_000, isCurrent, prompt, confirm);
}

/**
 * 让编辑器先同步输入状态。只提交一次，等 Gemini 清空输入框再报告成功。
 */
export async function triggerSend(
  doc: Document,
  editor: HTMLElement,
  timeoutMs = 3_000,
  isCurrent: SendCheck = () => true,
  summaryPrompt?: string,
  confirm?: () => Promise<boolean>,
): Promise<TriggerSendResult> {
  const draft = summaryPrompt ?? editor.innerText ?? editor.textContent;
  if (!draft?.trim()) return { ok: false, reason: '输入框为空' };

  const deadline = Date.now() + timeoutMs;
  let button: HTMLButtonElement | null = null;
  let previous: HTMLButtonElement | null = null;
  let rebound = false;
  do {
    // 冷启动时输入框先出现，发送控件还在初始化和切换。等待加载完成且按钮稳定。
    await new Promise((resolve) => setTimeout(resolve, 150));
    const stopped = stopReason(isCurrent);
    if (stopped) return { ok: false, reason: stopped };
    if (summaryPrompt) {
      if (!isNewGeminiChat(doc)) return { ok: false, reason: 'Gemini 已进入另一段对话，请检查原对话。' };
      if (!editor.isConnected || !isEditorCandidate(editor)) {
        const next = findGeminiEditor(doc);
        if (!next && Date.now() < deadline) continue;
        if (!next || rebound) return { ok: false, reason: 'Gemini 输入框重新加载失败，未发送。' };
        if (!hasDraft(next)) insertPromptIntoEditor(doc, next, summaryPrompt);
        if (hasAttachment(next) || !matchesPrompt(next, summaryPrompt)) {
          return { ok: false, reason: '新输入框里已有其他内容，已保留，未发送。' };
        }
        editor = next;
        previous = null;
        rebound = true;
      }
    }
    button = findGeminiSendButton(doc, editor);
    if (button && previous === button && doc.readyState === 'complete') break;
    previous = button;
  } while (Date.now() < deadline);

  // 写入可能阻塞主线程。必须等侧栏重新核对来源后才能提交，过期的任务不会迟到发送。
  if (confirm && !await confirm()) return { ok: false, reason: '本次总结已取消，未发送。' };
  const stopped = stopReason(isCurrent);
  if (stopped) return { ok: false, reason: stopped };
  if (summaryPrompt && !isNewGeminiChat(doc)) return { ok: false, reason: 'Gemini 已切换对话，未发送。' };
  if (!editor.isConnected) return { ok: false, reason: '输入框已关闭，未发送。' };
  if (hasAttachment(editor)) return { ok: false, reason: '输入框新增了附件，未发送。' };
  if (summaryPrompt ? !matchesPrompt(editor, summaryPrompt) : (editor.innerText ?? editor.textContent) !== draft)
    return { ok: false, reason: '输入框文字与待发送内容不一致，未发送。' };
  if (button) {
    if (!button.isConnected || !isButtonActionable(button)) {
      return { ok: false, reason: '发送按钮已变化，未发送。' };
    }
    button.click();
  } else {
    const scope = editor.closest('input-area-v2, input-container, form') ?? doc;
    if (scope.querySelector(SEND_BUTTON_SELECTORS.join(',') + ', button[aria-label*="停止"], button[aria-label*="Stop" i]')) {
      return { ok: false, reason: 'Gemini 的发送按钮暂不可用，请检查输入框或等待当前回答结束。' };
    }
    editor.focus();
    const init = { key: 'Enter', code: 'Enter', bubbles: true, cancelable: true };
    editor.dispatchEvent(new KeyboardEvent('keydown', init));
    editor.dispatchEvent(new KeyboardEvent('keyup', init));
  }

  const confirmationDeadline = Date.now() + (summaryPrompt ? 10_000 : 3_000);
  do {
    const current = editor.isConnected ? editor : findGeminiEditor(doc);
    if (current && !current.textContent?.trim()) return { ok: true };
    await new Promise((resolve) => setTimeout(resolve, 100));
  } while (Date.now() < confirmationDeadline);
  return { ok: false, reason: '未确认发送，请检查 Gemini 输入框' };
}
