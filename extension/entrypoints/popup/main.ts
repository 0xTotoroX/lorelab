/**
 * [INPUT]: 当前标签页与显式字幕分享偏好
 * [OUTPUT]: 站点煤球开关、字幕授权和固定快捷操作
 * [POS]: 浏览器工具栏弹窗。独立操作不改变下一次的处理方式
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { isSummarizableWebpageUrl } from '../../shared/prompt';
import { CAPTION_CONSENT, dockSiteKey, type PagePanelAction, type RuntimeMessage } from '../../shared/types';
import { identifyVideo } from '../../shared/video';

function report(text: string) {
  const notice = document.getElementById('notice')!;
  notice.textContent = text;
  notice.hidden = false;
}

async function bindSwitch(id: string, key: string, inverted = false) {
  const input = document.getElementById(id) as HTMLInputElement;
  const stored = await chrome.storage.local.get(key);
  input.checked = (stored[key] === true) !== inverted;
  input.disabled = false;
  input.onchange = async () => {
    input.disabled = true;
    try {
      if (input.checked !== inverted) await chrome.storage.local.set({ [key]: true });
      else await chrome.storage.local.remove(key);
    } catch {
      input.checked = !input.checked;
      report('无法保存设置，请重试。');
    } finally { input.disabled = false; }
  };
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.id === undefined) return;
  const url = tab.url && (identifyVideo(tab.url) || isSummarizableWebpageUrl(tab.url)) ? new URL(tab.url) : undefined;
  const actions: Record<string, PagePanelAction> = {
    'open-panel': 'chat', 'new-chat': 'new-chat', summarize: 'summarize', local: 'local',
  };
  for (const [id, action] of Object.entries(actions)) {
    const button = document.getElementById(id) as HTMLButtonElement;
    button.disabled = !url && (action === 'summarize' || action === 'local');
    button.onclick = async () => {
      const result = await chrome.runtime.sendMessage({
        type: 'PAGE_PANEL_ACTION', tabId: tab.id, url: tab.url, action,
      } satisfies RuntimeMessage)
        .catch(() => undefined);
      if (result?.ok) window.close();
      else report('无法打开侧栏，请刷新网页后重试。');
    };
  }
  await bindSwitch('share-captions', CAPTION_CONSENT);
  if (url) {
    document.getElementById('site')!.textContent = url.hostname;
    await bindSwitch('show-dock', dockSiteKey(url.origin), true);
  }
}

void init().catch(() => report('无法读取 LoreLab 设置，请重新打开弹窗。'));
