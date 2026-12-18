import { afterEach, expect, it, vi } from 'vitest';
import { createReferences, rememberReference } from '../entrypoints/sidepanel/references';
import { FRAME_MESSAGE_SOURCE, type ReferenceRequest, type ReferenceUpdate, type SummarySource } from '../shared/types';
import { readPageText, readSelection } from '../shared/page-text';
import { attachReference, createReferenceComposer } from '../shared/reference-composer';
import { findGeminiEditor, findGeminiSendButton, insertPromptIntoEditor, matchesPrompt } from '../shared/geminiDom';

const url = 'https://example.org/article';
const page: SummarySource = { kind: 'webpage', url, pageUrl: url, tabId: 1, title: '示例文章' };
const bili = 'https://www.bilibili.com/video/BV1C3tAegE3u?p=2';
const video: SummarySource = { ...page, kind: 'bilibili', url: bili, pageUrl: bili };
const app = 'https://gemini.google.com/u/1/app';
const thread = app + '/abc123';

function mock(source = page) {
  const session: Record<string, unknown> = {};
  const prefs: Record<string, boolean> = {};
  const fresh = vi.fn().mockResolvedValue(true);
  const send = vi.fn().mockImplementation(async m => ({ ok: true, text: m.selectionOnly ? undefined : '来源内容' }));
  vi.stubGlobal('chrome', {
    runtime: { sendMessage: send },
    storage: {
      session: { get: async () => session, set: async (v: object) => { Object.assign(session, v); } },
      local: { get: async () => prefs },
    },
  });
  const refs = createReferences(() => source, fresh);
  const response = vi.fn();
  async function request(action: ReferenceRequest['action'], route = thread, id = 'one') {
    let result: ReferenceUpdate | undefined;
    await refs.handle({ type: 'FRAME_REFERENCE', source: FRAME_MESSAGE_SOURCE, route, action, id },
      v => { result = v; response(v); });
    return result;
  }
  return { request, response, refs, session, prefs, fresh, send };
}

afterEach(() => {
  vi.restoreAllMocks();
  document.getSelection()?.removeAllRanges();
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

const lexical = `<form>
  <div role="textbox" contenteditable="true" data-test-id="prompt-input" data-lexical-editor="true"><p><br></p></div>
  <button type="submit" data-test-id="send-button">发送</button>
</form>`;

it('mounts once above the active Gemini form, follows editor replacement and preserves the draft', async () => {
  document.body.innerHTML = '<form><div role="textbox" contenteditable="true"></div><button aria-label="发送"></button></form>';
  const post = vi.fn();
  const composer = createReferenceComposer(post);
  try {
    expect(document.querySelector('.lorelab-reference')).toBeNull();
    document.body.insertAdjacentHTML('beforeend', lexical);
    await vi.waitFor(() => expect(document.querySelector('.lorelab-cite')?.textContent).toBe('引用当前页'));
    const row = document.querySelector('.lorelab-reference')!;
    const editor = findGeminiEditor(document)!;
    expect(row.nextElementSibling?.querySelector('[data-test-id="prompt-input"]')).toBe(editor);
    expect(findGeminiSendButton(document)).toBe(editor.closest('form')!.querySelector('button'));
    editor.innerHTML = '<p><span data-lexical-text="true">保留的问题</span></p>';
    editor.closest('form')!.hidden = true;
    document.body.insertAdjacentHTML('beforeend', '<input-area-v2><rich-textarea><div contenteditable="true"></div></rich-textarea></input-area-v2>');
    await vi.waitFor(() => expect(row.nextElementSibling?.localName).toBe('input-area-v2'));
    expect(document.querySelectorAll('.lorelab-reference')).toHaveLength(1);
    document.querySelector('input-area-v2')!.remove();
    editor.closest('form')!.hidden = false;
    await vi.waitFor(() => expect(row.nextElementSibling?.querySelector('[data-test-id="prompt-input"]')).toBe(editor));
    expect(editor.textContent).toBe('保留的问题');
    expect(post).not.toHaveBeenCalled();
  } finally {
    composer.destroy();
  }
  expect(document.querySelector('.lorelab-reference')).toBeNull();
});

it('uses Lexical plain-text paste for the question and a single appendix, checking lines and link targets', () => {
  document.body.innerHTML = lexical;
  const editor = findGeminiEditor(document)!;
  const question = '请解释\n第二行';
  const appendix = '引用资料\n' + url;
  // Lexical 在 selectionchange 里记录选区，粘贴时使用记录下来的位置。
  let appendAtEnd = false;
  const onSelection = () => {
    const selection = document.getSelection()!;
    appendAtEnd = selection.isCollapsed && selection.anchorNode === editor
      && selection.anchorOffset === editor.childNodes.length;
  };
  document.addEventListener('selectionchange', onSelection);
  const paste = vi.fn((event: ClipboardEvent) => {
    event.preventDefault();
    const text = event.clipboardData!.getData('text/plain');
    if (!appendAtEnd) editor.replaceChildren();
    const lines = text.split('\n');
    if (editor.textContent) lines.shift();
    for (const line of lines) {
      const p = document.createElement('p');
      const node = document.createElement(!line ? 'br' : line === url ? 'a' : 'span');
      if (node instanceof HTMLAnchorElement) node.href = url;
      if (line) node.dataset.lexicalText = 'true';
      node.textContent = line;
      p.append(node);
      editor.append(p);
    }
  });
  editor.addEventListener('paste', paste);
  try {
    expect(insertPromptIntoEditor(document, editor, question)).toBe(true);
    document.getSelection()!.collapse(editor.querySelector('span')!.firstChild, 1);
    onSelection();
    expect(attachReference(editor, appendix)).toBe(true);
  } finally {
    document.removeEventListener('selectionchange', onSelection);
  }
  expect(attachReference(editor, appendix)).toBe(true);
  expect(paste).toHaveBeenCalledTimes(2);
  expect(matchesPrompt(editor, question + '\n\n' + appendix)).toBe(true);
  expect(matchesPrompt(editor, question + '\n' + appendix)).toBe(false);
  editor.querySelector('a')!.href = url + '/other';
  expect(matchesPrompt(editor, question + '\n\n' + appendix)).toBe(false);
  expect(attachReference(editor, appendix)).toBe(false);
  expect(paste).toHaveBeenCalledTimes(2);
});

it('adds a single appendix to the existing question and leaves other attachments alone', () => {
  document.body.innerHTML = '<input-container><rich-textarea><div contenteditable="true">我的问题</div></rich-textarea></input-container>';
  const editor = document.querySelector('div')!;
  const insert = vi.fn((_command: string, _ui: boolean, text: string) => {
    editor.append(document.createTextNode(text));
    return true;
  });
  Object.defineProperty(document, 'execCommand', { value: insert, configurable: true });
  try {
    expect(attachReference(editor, '引用资料')).toBe(true);
    expect(attachReference(editor, '引用资料')).toBe(true);
    expect(editor.textContent).toBe('我的问题\n\n引用资料');
    expect(insert).toHaveBeenCalledOnce();
    editor.parentElement!.append(document.createElement('file-preview'));
    expect(attachReference(editor, '其他资料')).toBe(false);
    expect(insert).toHaveBeenCalledOnce();
  } finally {
    Reflect.deleteProperty(document, 'execCommand');
  }
});

it('does not read the page until send, commits only after send, and deduplicates within a thread', async () => {
  const { request, session, send } = mock();
  expect(send).not.toHaveBeenCalled();
  expect(await request('pick')).toMatchObject({ state: 'ready', label: '示例文章' });
  expect(send).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ selectionOnly: true }));
  expect(await request('prepare')).toMatchObject({ state: 'content', text: expect.stringContaining('来源内容') });
  expect(session).toEqual({});
  await request('sent');
  expect(JSON.stringify(session)).not.toContain(url);
  expect(JSON.stringify(session)).not.toContain('来源内容');
  expect(await request('pick')).toMatchObject({ label: '已引用 · 示例文章' });
  expect(await request('prepare')).toMatchObject({ text: expect.not.stringContaining('来源内容') });
  expect(send.mock.calls.filter(([m]) => !m.selectionOnly)).toHaveLength(1);
  await request('sent');
  await request('pick', app + '/another');
  expect(await request('prepare', app + '/another')).toMatchObject({ text: expect.stringContaining('来源内容') });
});

it('recognizes a summary as already shared and binds the first chat message when its address arrives', async () => {
  const { request, refs, session } = mock();
  await rememberReference(thread, page);
  expect(await request('pick')).toMatchObject({ label: '已引用 · 示例文章' });
  await request('cancel');
  await request('pick', app);
  await request('prepare', app);
  await request('sent', app);
  expect(Object.keys(session)).toHaveLength(1);
  refs.onRoute(app + '/new');
  await vi.waitFor(() => expect(Object.keys(session)).toHaveLength(2));
  expect(await request('pick', app + '/new')).toMatchObject({ label: '已引用 · 示例文章' });
});

it('prefers the selected text even on Bilibili, without disclosing the transcript or persisting the selection', async () => {
  const { request, session, send } = mock(video);
  send.mockResolvedValue({ ok: true, text: '选中片段' });
  expect(await request('pick')).toMatchObject({ label: '选中文字 · 4 字', state: 'ready' });
  expect(await request('prepare')).toMatchObject({ text: expect.stringContaining('选中片段') });
  await request('sent');
  expect(JSON.stringify(session)).not.toContain('选中片段');
  expect(send).toHaveBeenCalledTimes(1);
  send.mockResolvedValueOnce({ ok: true, text: '不同片段' });
  expect(await request('pick')).toMatchObject({ label: '选中文字 · 4 字' });
});

it('uses the YouTube link alone without collecting text or subtitles', async () => {
  const link = 'https://www.youtube.com/watch?v=abcDEF12345';
  const { request, send } = mock({ ...page, kind: 'youtube', url: link });
  await request('pick');
  expect(await request('prepare')).toMatchObject({ state: 'content', text: expect.stringContaining(link) });
  expect(send).toHaveBeenCalledTimes(1);
});

it('requires consent before Bilibili extraction and scopes one-use permission to this part', async () => {
  const { request, send, prefs } = mock(video);
  expect(await request('pick')).toMatchObject({ state: 'consent', label: expect.stringContaining('第 2 P') });
  expect(await request('prepare')).toMatchObject({ state: 'consent' });
  expect(send).toHaveBeenCalledTimes(1);
  expect(await request('allow')).toMatchObject({ state: 'ready' });
  expect(await request('prepare')).toMatchObject({ text: expect.stringContaining('来源内容') });
  expect(send).toHaveBeenLastCalledWith(expect.objectContaining({ source: video, allowOnce: true }));
  expect(prefs).toEqual({});
  await request('sent');
  expect(await request('pick')).toMatchObject({ state: 'ready', label: expect.stringContaining('已引用') });
  expect(await request('pick', app)).toMatchObject({ state: 'consent' });
});

it('drops late content after revocation, cancellation or a source change', async () => {
  const { request, send, prefs, fresh, response } = mock(video);
  prefs.lorelabShareBiliCaptions = true;
  await request('pick');
  prefs.lorelabShareBiliCaptions = false;
  expect(await request('prepare')).toMatchObject({ state: 'error' });
  prefs.lorelabShareBiliCaptions = true;
  await request('pick');
  let resolve!: (value: object) => void;
  send.mockReturnValueOnce(new Promise(done => { resolve = done; }));
  const wait = request('prepare');
  await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(4));
  await request('cancel');
  resolve({ ok: true, text: '不应送出' });
  expect(await wait).toBeUndefined();
  await request('pick');
  fresh.mockResolvedValue(false);
  expect(await request('prepare')).toMatchObject({ state: 'error' });
  expect(response.mock.calls.some(([m]) => m.state === 'content')).toBe(false);
});

it('picks a recognized article body and removes menus when falling back to the whole page', () => {
  document.body.innerHTML = '<nav>网站导航栏</nav><div id="paragraph"><p>文章正文</p></div><footer>版权信息</footer>';
  expect(readPageText(200001, location.href)).toBe('文章正文');
  document.getElementById('paragraph')!.removeAttribute('id');
  expect(readPageText(200001, location.href)).toBe('文章正文');
  expect(readPageText(200001, url)).toBeUndefined();
  const range = document.createRange();
  range.selectNodeContents(document.querySelector('p')!);
  document.getSelection()!.addRange(range);
  expect(readSelection(200001, location.href)).toBe('文章正文');
  expect(readSelection(200001, url)).toBeUndefined();
});

it('does not resend a page in the gap between editor confirmation and thread assignment', async () => {
  const { request, send } = mock();
  await request('pick', app);
  await request('prepare', app);
  await request('sent', app);
  expect(await request('pick', app, 'followup')).toMatchObject({ label: '已引用 · 示例文章' });
  await request('prepare', app, 'followup');
  expect(send.mock.calls.filter(([m]) => !m.selectionOnly)).toHaveLength(1);
});

it('does not dispatch late edits to a different chat, or mark a cancelled send as delivered', async () => {
  const { request, session, send } = mock();
  await request('pick');
  expect(await request('prepare', thread + 'b')).toMatchObject({ state: 'error' });
  expect(send).toHaveBeenCalledOnce();
  await request('pick');
  await request('prepare');
  await request('cancel');
  await request('sent');
  expect(session).toEqual({});
});
