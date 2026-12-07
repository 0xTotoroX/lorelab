import { defineConfig } from 'wxt';

export default defineConfig({
  manifest: {
    name: 'LoreLab',
    description: 'LoreLab 浏览器扩展：侧边栏 Gemini 网页/视频总结与本地 LoreLab 协作',
    version: '0.1.0',
    permissions: [
      'sidePanel',
      'declarativeNetRequest',
      'storage',
      'tabs',
      'activeTab',
      'scripting',
      'nativeMessaging',
    ],
    host_permissions: ['https://gemini.google.com/*'],
    optional_host_permissions: ['http://*/*', 'https://*/*'],
    declarative_net_request: {
      rule_resources: [
        {
          id: 'gemini_iframe_rules',
          enabled: true,
          path: 'rules.json',
        },
      ],
    },
    action: {
      default_title: '打开 LoreLab 侧边栏',
    },
    icons: {
      16: 'icon/16.png',
      32: 'icon/32.png',
      48: 'icon/48.png',
      128: 'icon/128.png',
    },
    web_accessible_resources: [
      {
        resources: ['icon/soot-mark.png'],
        matches: [
          'https://www.youtube.com/*', 'https://bilibili.com/*',
          'https://www.bilibili.com/*', 'https://m.bilibili.com/*', 'https://search.bilibili.com/*',
        ],
      },
    ],
    commands: {
      'summarize-current-video': {
        suggested_key: {
          default: 'Alt+Shift+Y',
          mac: 'Alt+Shift+Y',
        },
        description: '在 LoreLab 侧边栏总结当前视频或网页',
      },
    },
  },
});
