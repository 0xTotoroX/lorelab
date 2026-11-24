import { defineConfig } from 'wxt';

export default defineConfig({
  manifest: {
    name: 'LoreLab',
    description: 'LoreLab 浏览器扩展：在侧边栏打开 Gemini，一键总结 YouTube 视频',
    version: '0.1.0',
    permissions: ['sidePanel', 'declarativeNetRequest', 'storage', 'tabs'],
    host_permissions: ['https://gemini.google.com/*'],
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
    commands: {
      'summarize-current-video': {
        suggested_key: {
          default: 'Alt+Shift+Y',
          mac: 'Alt+Shift+Y',
        },
        description: '在 LoreLab 侧边栏总结当前 YouTube 视频',
      },
    },
  },
});
