/**
 * [INPUT]: 内嵌 Gemini 的 Quill / Lexical 编辑器、用户点击或回车、来自侧栏的引用状态
 * [OUTPUT]: 输入框旁的引用标签，用户提交时一次性附加资料
 * [POS]: 未引用时不接管发消息。用户问题始终留在 Gemini 编辑器内
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { appendLexicalReference, findGeminiEditor, findGeminiSendButton, hasAttachment, triggerSend } from './geminiDom';
import { FRAME_MESSAGE_SOURCE, type ReferenceRequest, type ReferenceUpdate } from './types';

const currentRoute = () => location.origin + location.pathname;

export function attachReference(editor: HTMLElement, text: string) {
  const doc = editor.ownerDocument;
  const original = editor.textContent ?? '';
  if (!original.trim() || !text.trim() || hasAttachment(editor)) return false;
  editor.focus();
  if (editor.textContent !== original || hasAttachment(editor)) return false;
  if (editor.dataset.lexicalEditor === 'true') return appendLexicalReference(editor, text);
  const normalize = (s: string) => s.replace(/[\r\n]/g, '').replace(/\u00a0/g, ' ');
  if (normalize(original).endsWith(normalize(text))) return true;
  const range = doc.createRange();
  range.selectNodeContents(editor);
  range.collapse(false);
  const selection = doc.getSelection();
  if (!selection) return false;
  selection.removeAllRanges();
  selection.addRange(range);
  const extra = '\n\n' + text;
  if (!doc.execCommand('insertText', false, extra)) return false;
  // Quill 的段落分隔不是文本节点，只容许分段与不换行空格的排版差异。
  return normalize(editor.textContent || '') === normalize(original + extra);
}

export function createReferenceComposer(post: (request: ReferenceRequest) => void) {
  const lifetime = new AbortController();
  const row = document.createElement('div');
  row.className = 'lorelab-reference';
  const action = document.createElement('button');
  const remove = document.createElement('button');
  action.type = remove.type = 'button';
  action.className = 'lorelab-cite';
  remove.className = 'lorelab-uncite';
  remove.setAttribute('aria-label', '移除引用');
  remove.textContent = '×';
  action.setAttribute('aria-live', 'polite');
  row.append(action, remove);

  let id = '';
  let route = '';
  let phase = 'idle';
  let request: { editor: HTMLElement; draft: string } | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;

  function render(state: string, label: string) {
    phase = row.dataset.state = state;
    action.textContent = label;
    action.title = label;
    action.disabled = state === 'loading' || state === 'ready' || state === 'sending';
    remove.hidden = state === 'idle' || state === 'sending';
  }

  function notify(type: ReferenceRequest['action']) {
    post({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_REFERENCE', action: type, id, route: currentRoute() });
  }

  function reset(message?: string) {
    clearTimeout(timer);
    if (id) notify('cancel');
    id = route = '';
    request = undefined;
    if (message) render('error', message);
    else render('idle', '引用当前页');
  }
  reset();

  let mountedEditor: HTMLElement | null = null;
  function mount() {
    // 新版把输入框和发送按钮放进 form。引用放在表单外，避免变成提交控件。
    mountedEditor = findGeminiEditor(document);
    const area = mountedEditor?.closest('input-area-v2, form') ?? mountedEditor?.closest('rich-textarea');
    if (!area) row.remove();
    else if (area.previousElementSibling !== row) area.before(row);
  }

  function pick() {
    if (phase === 'consent') {
      notify('allow');
      render('loading', '正在确认…');
      return;
    }
    if (phase !== 'idle' && phase !== 'error') return;
    id = crypto.randomUUID();
    route = currentRoute();
    render('loading', '正在读取来源…');
    notify('pick');
    timer = setTimeout(() => reset('读取超时，点此重试'), 15_000);
  }

  function submit() {
    if (phase !== 'ready' || !id) return;
    const editor = findGeminiEditor(document);
    if (route !== currentRoute()) return reset('对话已切换，请重新引用');
    if (!editor?.textContent?.trim()) return;
    if (hasAttachment(editor)) return reset('请先移除附件，再引用当前页');
    request = { editor, draft: editor.innerHTML };
    render('loading', '正在准备引用…');
    notify('prepare');
    timer = setTimeout(() => reset('读取超时，点此重试'), 300_000);
  }

  async function receive(update: ReferenceUpdate) {
    if (update.state === 'reset') return reset();
    if (!id || update.id !== id) return;
    clearTimeout(timer);
    if (route !== currentRoute()) return reset('对话已切换，请重新引用');
    if (update.state === 'error') return reset(update.message);
    if (update.state === 'consent') {
      render('consent', '允许本次向 Gemini 发送 B 站字幕');
      action.title = update.label;
      return;
    }
    if (update.state === 'ready') {
      render('ready', update.label);
      findGeminiEditor(document)?.focus();
      return;
    }
    if (update.state !== 'content' || !request) return;
    const { editor, draft } = request;
    request = undefined;
    if (findGeminiEditor(document) !== editor || editor.innerHTML !== draft) {
      return reset('问题已更改，未发送。点此重新引用');
    }
    render('sending', '正在发送引用…');
    const stillCurrent = () => id === update.id && route === currentRoute() && !lifetime.signal.aborted;
    try {
      if (!attachReference(editor, update.text)) return reset('未能完整加入引用，请检查输入框');
      const result = await triggerSend(document, editor, 3_000, stillCurrent);
      if (id !== update.id) return;
      if (!result.ok) return reset('未确认发送，请检查输入框和对话');
      notify('sent');
      id = '';
      reset();
    } catch {
      if (id === update.id) reset('未发送引用，请检查输入框');
    }
  }

  function routeChanged() {
    if (phase === 'error' || (id && phase !== 'sending' && route !== currentRoute())) reset();
    mount();
  }

  const capture = { capture: true, signal: lifetime.signal };
  window.addEventListener('click', event => {
    if (!event.isTrusted) return;
    const target = (event.target as Element)?.closest?.('button');
    if (!target) return;
    if (target === action || target === remove) {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (target === remove) reset();
      else pick();
    } else if (phase !== 'idle' && target === findGeminiSendButton(document)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      submit();
    }
  }, capture);
  window.addEventListener('keydown', event => {
    if (phase === 'idle' || !event.isTrusted || event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Escape' && phase !== 'sending') return reset();
    if (event.key !== 'Enter' || event.shiftKey || event.altKey ||
        !findGeminiEditor(document)?.contains(event.target as Node)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!event.repeat) submit();
  }, capture);

  const observer = new MutationObserver(records => {
    if (!row.isConnected || !mountedEditor?.isConnected || records.some(record =>
      record.type === 'attributes' && (record.target as Element).contains(mountedEditor))) mount();
  });
  observer.observe(document.body, { childList: true, subtree: true,
    attributeFilter: ['contenteditable', 'hidden', 'inert', 'aria-hidden'] });
  window.addEventListener('resize', mount, { signal: lifetime.signal });
  document.addEventListener('visibilitychange', mount, { signal: lifetime.signal });
  mount();
  return { receive, routeChanged, destroy() {
    lifetime.abort();
    clearTimeout(timer);
    observer.disconnect();
    row.remove();
  } };
}
