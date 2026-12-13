/**
 * [INPUT]: 依赖 shared/geminiDom 的编辑器定位、安全写入与发送工具，以及 shared/types 的跨框架消息契约
 * [OUTPUT]: 同步主题、按需引用、区分旧输入与新编辑，提交前核对任务并回传对话地址
 * [POS]: 仅由侧栏直接嵌入的 Gemini 文档向父窗口移交专用消息端口
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
  findGeminiEditor,
  hasDraft,
  isSummaryWrite,
  sendSummaryPrompt,
  waitForGeminiEditor,
} from '../shared/geminiDom';
import {
  FRAME_MESSAGE_SOURCE,
  HOST_MESSAGE_SOURCE,
  type FrameToHostMessage,
  type HostToFrameMessage,
} from '../shared/types';
import './gemini-panel.css';
import { createReferenceComposer } from '../shared/reference-composer';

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
    let composer: ReturnType<typeof createReferenceComposer> | undefined;
    ctx.onInvalidated(() => {
      composer?.destroy();
      themeObserver.disconnect();
      port1.close();
      delete document.documentElement.dataset.lorelabSidepanel;
    });

    const replyToHost = (msg: FrameToHostMessage) => {
      if (ctx.isValid) port1.postMessage(msg);
    };

    let dirty = false;
    const reportDraft = () => {
      const next = hasDraft(findGeminiEditor(document));
      if (dirty === next) return;
      dirty = next;
      replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_DRAFT', dirty });
    };
    ctx.addEventListener(document, 'input', event => {
      if (!isSummaryWrite(event.target)) reportDraft();
    }, true);
    let userEdits = 0;
    ctx.addEventListener(document, 'beforeinput', event => {
      if (!event.isTrusted || isSummaryWrite(event.target) || !findGeminiEditor(document)?.contains(event.target as Node)) return;
      userEdits++;
      replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_USER_EDIT' });
    }, true);
    // Gemini 清空编辑器不一定触发 input，单页切换历史会话也不会重载 iframe。
    let route = '';
    const checkEditor = () => {
      if (ctx.isInvalid) return;
      const url = location.origin + location.pathname;
      if (url !== route) {
        route = url;
        composer?.routeChanged();
        replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_ROUTE', url });
      }
      reportDraft();
    };
    ctx.addEventListener(window, 'wxt:locationchange', checkEditor);
    const editorTimer = window.setInterval(() => {
      if (route !== location.origin + location.pathname) checkEditor();
      else if (dirty) reportDraft();
    }, 750);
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
    let finishCheck: ((allowed: boolean) => void) | undefined;
    ctx.onInvalidated(() => finishCheck?.(false));
    const confirmSend = (jobId: string) => new Promise<boolean>(resolve => {
      if (ctx.isInvalid || sending !== jobId) return resolve(false);
      const timer = window.setTimeout(() => finishCheck?.(false), 10_000);
      finishCheck = allowed => {
        clearTimeout(timer);
        finishCheck = undefined;
        resolve(allowed);
      };
      replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_PREPARED', jobId });
    });
    const handleInjectAndSend = async (jobId: string, prompt: string) => {
      if (sending === jobId) return;
      finishCheck?.(false);
      sending = jobId;
      const before = userEdits;
      const editor = await waitForGeminiEditor(document, 15_000);
      if (ctx.isInvalid || sending !== jobId) return;
      if (!editor) {
        replyToHost({
          source: FRAME_MESSAGE_SOURCE,
          type: 'FRAME_SEND_RESULT',
          jobId,
          ok: false,
          reason: !innerWidth || !innerHeight ? '侧栏尚未显示，请回到原网页打开侧栏后重试。'
            : 'Gemini 输入框尚未加载，请检查登录和网络后重试。',
          retryFresh: !!document.querySelector('user-query, model-response'),
        });
        return;
      }

      const sendResult = await sendSummaryPrompt(document, editor, prompt, () => {
        if (ctx.isInvalid) return '扩展已更新，请刷新原网页后重试。';
        if (sending !== jobId) return '本次总结已取消，未发送。';
        if (userEdits !== before) return '准备期间检测到新输入，已保留，未发送。';
        return true;
      }, () => confirmSend(jobId));
      reportDraft();
      replyToHost({
        source: FRAME_MESSAGE_SOURCE,
        type: 'FRAME_SEND_RESULT',
        jobId,
        ok: sendResult.ok,
        reason: sendResult.reason,
        retryFresh: sendResult.retryFresh,
      });
      if (sendResult.ok) trackReply(jobId);
    };

    port1.onmessage = (event: MessageEvent<HostToFrameMessage>) => {
      if (ctx.isInvalid) return;
      const data = event.data;
      if (!data || data.source !== HOST_MESSAGE_SOURCE) {
        return;
      }
      if (data.type === 'HOST_CANCEL_SEND' && sending === data.jobId) {
        sending = undefined;
        finishCheck?.(false);
        return;
      }
      if (data.type === 'HOST_CONFIRM_SEND' && sending === data.jobId) {
        finishCheck?.(true);
        return;
      }
      if (data.type === 'HOST_REFERENCE') {
        void composer?.receive(data);
        return;
      }

      if (data.type === 'HOST_SET_THEME' && typeof data.dark === 'boolean') {
        dark = data.dark;
        applyTheme();
        document.documentElement.dataset.lorelabSidepanel = '';
        composer ??= createReferenceComposer(replyToHost);
        themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class'] });
        return;
      }

      if (
        data.type === 'HOST_INJECT_AND_SEND' &&
        typeof data.jobId === 'string' &&
        typeof data.prompt === 'string'
      ) {
        void handleInjectAndSend(data.jobId, data.prompt).catch(() => {
          replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_SEND_RESULT', jobId: data.jobId,
            ok: false, reason: 'Gemini 输入框发生变化，请检查对话是否已发送。' });
        });
      }
    };

    window.parent.postMessage(
      { source: FRAME_MESSAGE_SOURCE, type: 'FRAME_READY' } satisfies FrameToHostMessage,
      expectedOrigin,
      [port2],
    );
  },
});
