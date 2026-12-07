/**
 * [INPUT]: 依赖 shared/geminiDom 的编辑器定位、安全写入与发送工具，以及 shared/types 的跨框架消息契约
 * [OUTPUT]: 在扩展内嵌 Gemini 中同步主题、透出侧栏底色、写入并发送提示词
 * [POS]: 仅由侧栏直接嵌入的 Gemini 文档向父窗口移交专用消息端口
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import {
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

    const notifyPointerEnter = () => {
      replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_POINTER_ENTER' });
    };

    const handleInjectAndSend = async (jobId: string, prompt: string) => {
      const editor = await waitForGeminiEditor(document, 10_000);
      if (ctx.isInvalid) return;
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

      const sendResult = await triggerSend(document, editor, 3_000);
      replyToHost({
        source: FRAME_MESSAGE_SOURCE,
        type: 'FRAME_SEND_RESULT',
        jobId,
        ok: sendResult.ok,
        reason: sendResult.reason,
      });
    };

    port1.onmessage = (event: MessageEvent<unknown>) => {
      if (ctx.isInvalid) return;
      const data = event.data as Partial<HostToFrameMessage> | null;
      if (!data || data.source !== HOST_MESSAGE_SOURCE) {
        return;
      }

      // 跨进程移动可能漏发 mouseleave。只在悬浮栏展开时监听下一次移动。
      if (data.type === 'HOST_WATCH_POINTER') {
        ctx.addEventListener(window, 'pointermove', notifyPointerEnter, { capture: true, once: true });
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
