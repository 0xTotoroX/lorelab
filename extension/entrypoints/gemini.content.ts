/**
 * [INPUT]: 依赖 shared/geminiDom 的编辑器定位、安全写入与发送工具，以及 shared/types 的跨框架消息契约
 * [OUTPUT]: 注册仅在扩展内嵌 Gemini iframe 中生效的内容脚本
 * [POS]: extension/entrypoints 的 iframe 桥接执行器，严格跳过顶层 gemini.google.com 标签页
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

export default defineContentScript({
  matches: ['https://gemini.google.com/*'],
  allFrames: true,
  runAt: 'document_idle',
  main() {
    // 严格保护独立标签页中的 Gemini：顶层窗口直接退出
    if (window.self === window.top) {
      return;
    }

    const expectedOrigin = new URL(chrome.runtime.getURL('')).origin;

    const replyToHost = (msg: FrameToHostMessage) => {
      window.parent.postMessage(msg, expectedOrigin);
    };

    const handleInjectAndSend = async (jobId: string, prompt: string) => {
      const editor = await waitForGeminiEditor(document, 10_000);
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

    window.addEventListener('message', (event: MessageEvent<unknown>) => {
      if (event.source !== window.parent || event.origin !== expectedOrigin) {
        return;
      }

      const data = event.data as Partial<HostToFrameMessage> | null;
      if (!data || data.source !== HOST_MESSAGE_SOURCE) {
        return;
      }

      if (data.type === 'HOST_PING_READY') {
        replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_READY' });
        return;
      }

      if (
        data.type === 'HOST_INJECT_AND_SEND' &&
        typeof data.jobId === 'string' &&
        typeof data.prompt === 'string'
      ) {
        void handleInjectAndSend(data.jobId, data.prompt);
      }
    });

    replyToHost({ source: FRAME_MESSAGE_SOURCE, type: 'FRAME_READY' });
  },
});
