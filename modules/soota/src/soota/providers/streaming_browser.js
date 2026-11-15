/*
[INPUT]: 国内视频站的单视频身份；由原生静音传输在自有页中执行。
[OUTPUT]: 当前页面/播放器身份及腾讯已解析字幕清单，不导出凭据。
[POS]: 只读既有播放器数据；必要播放只在已静音的自有页发生。
[PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
*/
(async () => {
  const request = __SOOTA_REQUEST__;
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const page = () => ({url: location.origin + location.pathname, title: document.title,
    restricted: /试看已结束|试看结束|应版权方要求|内容暂时无法观看/.test(document.body?.innerText || "")});
  if (request.platform === "tencent") {
    for (let i = 0; i < 80; i++) {
      const player = Object.values(window.SuperPlayer?.instancesMap || {}).find(p => p.currentPlayItem === request.id);
      const context = player?.flowManager?.currentFlowNodeChain?.nodes?.find(n => n.inputGetinfoCtx)?.inputGetinfoCtx;
      const data = context?.parseData || player?.getinfoCtx?.parseData;
      if (data?.vitem?.vid === request.id) {
        return JSON.stringify({...page(), native_id: data.vitem.vid, title: data.title,
          duration: data.duration, restricted: !!context.error || !!data.preview || page().restricted,
          tracks: (data.subtitleList || []).map(t => ({url: t.url, language: t.lang,
            format: t.captionType === 1 ? "srt" : "vtt", name: t.name})), manifest_ready: true});
      }
      await sleep(200);
    }
    return JSON.stringify({...page(), manifest_ready: false});
  }
  // 有些页面在广告开始播放后才请求正片信息。原生标签已先静音；不跳过广告或会员限制。
  for (let i = 0; i < 15; i++) {
    document.querySelectorAll("video,audio").forEach(media => {
      media.muted = true;
      void media.play().catch(() => {});
    });
    await sleep(1000);
  }
  return JSON.stringify({...page()});
})()
