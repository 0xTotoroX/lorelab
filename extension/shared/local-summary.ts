/**
 * [INPUT]: 已核对的网页快照或视频标识
 * [OUTPUT]: LoreLab 采集的字幕，或本机 Codex 生成的总结
 * [POS]: 后台唯一原生消息入口。字幕仅返回发起请求的侧栏
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { updateResult, type SummaryState } from './summary-state';
import type { SummarySource } from './types';
import { MAX_CONTENT_BYTES } from './prompt';

type NativeResult = { title: string; text: string };
type Progress = (phase: 'collecting' | 'summarizing' | 'validating', title?: string) => void;

function runNative(source: SummarySource, captions: boolean, progress: Progress, pageText?: string) {
  return new Promise<NativeResult>((resolve, reject) => {
    const port = chrome.runtime.connectNative('com.lorelab.local_summary');
    const finish = (result: NativeResult | string) => {
      if (typeof result === 'string') reject(new Error(result));
      else resolve(result);
      port.disconnect();
    };
    port.onDisconnect.addListener(() => {
      const detail = chrome.runtime.lastError?.message ?? '';
      reject(new Error(/not found|forbidden|access/i.test(detail)
        ? '浏览器找不到 LoreLab 本地连接，请按扩展安装说明登记后重试。'
        : 'LoreLab 本地连接中断，请重试。'));
    });
    port.onMessage.addListener(event => {
      const title = typeof event?.title === 'string' ? event.title : source.title;
      if (['collecting', 'summarizing', 'validating'].includes(event?.phase)) {
        progress(event.phase, title);
        return;
      }
      if (event?.phase === 'error' && typeof event.message === 'string') return finish(event.message);
      const text = captions ? event?.text : event?.markdown;
      if (event?.phase !== (captions ? 'captions' : 'complete') || !title ||
          typeof text !== 'string' || !text.trim() || (captions &&
          (event.url !== source.url || new TextEncoder().encode(text).length > MAX_CONTENT_BYTES))) {
        return finish('LoreLab 未返回与当前来源匹配的内容，请检查本地连接版本。');
      }
      finish({ title, text });
    });
    const { url } = source;
    port.postMessage(captions ? { url, action: 'captions' } : pageText === undefined
      ? { url } : { url, title: source.title || new URL(url).hostname, text: pageText });
  });
}

export function collectCaptions(source: SummarySource) {
  return runNative(source, true, () => {});
}

// 后台保留连接。关闭侧栏不打断本地任务，只有已完成的正文才进入会话存储。
export async function startLocalSummary(source: SummarySource, state: SummaryState, text?: string) {
  let writes = Promise.resolve();
  const publish = (change: Partial<SummaryState>) => {
    const next = { ...state, ...change };
    writes = writes.catch(() => {}).then(() => updateResult(source, next));
  };
  try {
    const result = await runNative(source, false, (phase, title) => publish({ phase, title }), text);
    publish({ phase: 'complete', title: result.title, markdown: result.text });
  } catch (error) {
    publish({ phase: 'error', message: error instanceof Error ? error.message : '本地总结失败，请重试。' });
  }
  return writes;
}
