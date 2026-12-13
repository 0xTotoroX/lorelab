/**
 * [INPUT]: 依赖 shared/geminiDom 的编辑器定位、安全写入与发送工具，以及 shared/types 的跨框架消息契约
 * [OUTPUT]: 同步主题、保护草稿、发送并回传已绑定的 Gemini 对话地址
 * [POS]: 仅由侧栏直接嵌入的 Gemini 文档向父窗口移交专用消息端口
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  findGeminiEditor,
  insertPromptIntoEditor,
  triggerSend,
  waitForGeminiEditor,
} from '../shared/geminiDom';
import {
  FRAME_MESSAGE_SOURCE,
  HOST_MESSAGE_SOURCE,
  type FrameToHostMessage,
  type HostToFrameMessage,
} from '../shared/types';
import './gemini-panel.css';

export default defineContentScript({
  matches: ['https://gemini.google.com/*'],
  allFrames: true,
  runAt: 'document_idle',
  main(ctx) {
    if (ctx.isInvalid || window.self === window.top) return;
    const expectedOrigin = new URL(chrome.runtime.getURL('')).origin;
    // allFrames 也会注入 Gemini 自己嵌套的页面。
    if (location.ancestorOrigins[0] !== expectedOrigin) return;
    const { port1, port2 } = new MessageChannel();

    // Gemini 在应用加载和切换会话时可能重新应用账号主题。只同步已握手的嵌入页。
    let dark = false;
    const applyTheme = () => {
      if (ctx.isInvalid) return;
      document.body.classList.toggle('dark-theme', dark);
      document.body.classList.toggle('light-theme', !dark);
      document.documentElement.style.colorScheme = dark ? 'only dark' : 'only light';
    };
    const themeObserver = new MutationObserver(applyTheme);
    ctx.onInvalidated(() => {
      themeObserver.disconnect();
      port1.close();
      delete document.documentElement.dataset.lorelabSidepanel;
    });

    const replyToHost = (msg: FrameToHostMessage) => {
      if (ctx.isValid) port1.postMessage(msg);
    };

    let dirty = false;
    const reportDraft = () => {
      const next = Boolean(findGeminiEditor(document)?.textContent?.trim());
      if (dirty === next) return;
      dirty = next;
      replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_DRAFT', dirty });
    };
    ctx.addEventListener(document, 'input', reportDraft, true);
    // Gemini 清空编辑器不一定触发 input，单页切换历史会话也不会重载 iframe。
    let route = '';
    const checkEditor = () => {
      if (ctx.isInvalid) return;
      const url = location.origin + location.pathname;
      if (url !== route) {
        route = url;
        replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_ROUTE', url });
      }
      reportDraft();
    };
    ctx.addEventListener(window, 'wxt:locationchange', checkEditor);
    const editorTimer = window.setInterval(() => { if (dirty) reportDraft(); }, 750);
    ctx.onInvalidated(() => clearInterval(editorTimer));
    checkEditor();

    // 只绑定发送后创建的首个会话，不跟随后续手动切换的历史对话。
    function trackReply(jobId: string) {
      let thread: string | undefined;
      const deadline = Date.now() + 240_000;
      const observe = () => {
        if (Date.now() > deadline) { clearInterval(timer); return; }
        const url = location.origin + location.pathname;
        if (!/^\/(?:u\/\d+\/)?app\/[a-zA-Z0-9_-]+\/?$/.test(location.pathname)) return;
        if (thread && thread !== url) { clearInterval(timer); return; }
        const answered = Boolean(document.querySelector('model-response')?.textContent?.trim() &&
          !document.querySelector('button[aria-label*="停止"], button[aria-label*="Stop" i], .stop-container button'));
        if (thread && !answered) return;
        thread = url;
        replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_THREAD', jobId, url, answered });
        if (answered) clearInterval(timer);
      };
      const timer = window.setInterval(observe, 500);
      ctx.onInvalidated(() => clearInterval(timer));
      observe();
    }

    let sending: string | undefined;
    const handleInjectAndSend = async (jobId: string, prompt: string) => {
      sending = jobId;
      const editor = await waitForGeminiEditor(document, 10_000);
      if (ctx.isInvalid || sending !== jobId) return;
      if (!editor) {
        replyToHost({
          source: FRAME_MESSAGE_SOURCE,
          type: 'FRAME_SEND_RESULT',
          jobId,
          ok: false,
          reason: '未找到 Gemini 输入框，请确认已登录',
        });
        return;
      }

      if (editor.textContent?.trim() || document.querySelector('user-query') ||
          !/^\/(?:u\/\d+\/)?app\/?$/.test(location.pathname)) {
        reportDraft();
        replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_SEND_RESULT', jobId, ok: false,
          reason: 'Gemini 已有草稿或其他对话，请先处理后再重试。' });
        return;
      }
      const inserted = insertPromptIntoEditor(document, editor, prompt);
      if (!inserted) {
        replyToHost({
          source: FRAME_MESSAGE_SOURCE,
          type: 'FRAME_SEND_RESULT',
          jobId,
          ok: false,
          reason: '写入提示词失败',
        });
        return;
      }

      const sendResult = await triggerSend(document, editor, 3_000, () => ctx.isValid && sending === jobId);
      reportDraft();
      replyToHost({
        source: FRAME_MESSAGE_SOURCE,
        type: 'FRAME_SEND_RESULT',
        jobId,
        ok: sendResult.ok,
        reason: sendResult.reason,
      });
      if (sendResult.ok) trackReply(jobId);
    };

    port1.onmessage = (event: MessageEvent<unknown>) => {
      if (ctx.isInvalid) return;
      const data = event.data as Partial<HostToFrameMessage> | null;
      if (!data || data.source !== HOST_MESSAGE_SOURCE) {
        return;
      }
      if (data.type === 'HOST_CANCEL_SEND' && sending === data.jobId) {
        sending = undefined;
        return;
      }

      if (data.type === 'HOST_SET_THEME' && typeof data.dark === 'boolean') {
        dark = data.dark;
        applyTheme();
        document.documentElement.dataset.lorelabSidepanel = '';
        themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class'] });
        return;
      }

      if (
        data.type === 'HOST_INJECT_AND_SEND' &&
        typeof data.jobId === 'string' &&
        typeof data.prompt === 'string'
      ) {
        void handleInjectAndSend(data.jobId, data.prompt);
      }
    };

    window.parent.postMessage(
      { source: FRAME_MESSAGE_SOURCE, type: 'FRAME_READY' } satisfies FrameToHostMessage,
      expectedOrigin,
      [port2],
    );
  },
});
