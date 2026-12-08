/**
 * [INPUT]: 当前标签页与扩展偏好
 * [OUTPUT]: 本站煤球开关、默认总结引擎、打开侧栏与对话操作
 * [POS]: LoreLab 工具栏按钮的原生弹窗
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

import { isSummarizableWebpageUrl } from '../../shared/prompt';
import {
  dockSiteKey, SUMMARY_MODE_KEYS, WEBPAGE_MODE_STORAGE_KEY, YOUTUBE_MODE_STORAGE_KEY,
  type ChatPanelAction, type ChatPanelState, type RuntimeMessage,
} from '../../shared/types';
import { identifyVideo } from '../../shared/video';

const site = document.getElementById('site')!;
const showDock = document.querySelector<HTMLInputElement>('#show-dock')!;
const openPanel = document.querySelector<HTMLButtonElement>('#open-panel')!;
const newChat = document.querySelector<HTMLButtonElement>('#new-chat')!;
const notice = document.getElementById('notice')!;

function report(text: string) {
  notice.textContent = text;
  notice.hidden = false;
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const url = tab?.url && (identifyVideo(tab.url) || isSummarizableWebpageUrl(tab.url)) ? new URL(tab.url) : undefined;
  const siteKey = url ? dockSiteKey(url.origin) : undefined;
  const values = await chrome.storage.local.get(siteKey ? [...SUMMARY_MODE_KEYS, siteKey] : SUMMARY_MODE_KEYS);

  if (url && siteKey) {
    site.textContent = url.hostname;
    showDock.disabled = false;
    showDock.checked = values[siteKey] !== true;
    showDock.addEventListener('change', async () => {
      const checked = showDock.checked;
      showDock.disabled = true;
      try {
        if (checked) await chrome.storage.local.remove(siteKey);
        else await chrome.storage.local.set({ [siteKey]: true });
      } catch {
        showDock.checked = !checked;
        report('无法保存本站设置。');
      } finally {
        showDock.disabled = false;
      }
    });
  }
  for (const [id, key] of [['webpage-mode', WEBPAGE_MODE_STORAGE_KEY], ['youtube-mode', YOUTUBE_MODE_STORAGE_KEY]]) {
    const select = document.getElementById(id) as HTMLSelectElement;
    let saved = values[key] === 'lorelab-local' ? 'lorelab-local' : 'gemini';
    select.value = saved;
    select.disabled = false;
    select.addEventListener('change', async () => {
      const value = select.value;
      select.disabled = true;
      try {
        await chrome.storage.local.set({ [key]: value });
        saved = value;
      } catch {
        select.value = saved;
        report('无法保存总结引擎。');
      } finally {
        select.disabled = false;
      }
    });
  }

  if (tab?.id !== undefined) {
    const tabId = tab.id;
    const chat = await chrome.runtime.sendMessage({
      type: 'PANEL_CHAT_CONTROL', tabId,
    } satisfies RuntimeMessage).catch(() => undefined) as ChatPanelState | undefined;
    openPanel.disabled = false;
    if (chat) {
      async function chatAction(action: ChatPanelAction) {
        const handled = await chrome.runtime.sendMessage({
          type: 'PANEL_CHAT_CONTROL', tabId, action,
        } satisfies RuntimeMessage).catch(() => false);
        if (handled) window.close();
        else report('侧栏对话状态已变化，请重新打开菜单。');
      }
      openPanel.textContent = '返回总结';
      openPanel.addEventListener('click', () => { void chatAction('return-to-summary'); });
      newChat.hidden = false;
      newChat.disabled = chat.newChatDisabled;
      newChat.addEventListener('click', () => { void chatAction('new-chat'); });
      return;
    }
    openPanel.addEventListener('click', () => {
      void chrome.sidePanel.open({ tabId }).then(() => window.close(), () => report('无法打开 LoreLab 侧栏。'));
    });
  }
}

void init().catch(() => report('无法读取 LoreLab 设置，请重新打开弹窗。'));
