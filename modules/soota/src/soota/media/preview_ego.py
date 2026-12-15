"""[INPUT]: 显式启用 Ego 的小红书图集链接和图序。
[OUTPUT]: 当前页面对应的单张图片地址，仅供短时下载，不记录登录数据。
[POS]: Soota 媒体预览的可选浏览器来源。
[PROTOCOL]: 页面结构或 Ego API 变化时复核原笔记身份、控件和图片编号。
"""

import json
import re
import shutil
import subprocess
import uuid
from urllib.parse import urlsplit

from soota.errors import SourceError

_PROGRAM = r"""
const task = await taskSpace(params.space);
const page = task.page("p1");
try {
  await page.goto(params.url,{timeout:18000});
  await page.waitForLoadState();
  for (let i=0; i<params.number;i++) {
    if (i) await page.click('.arrow-controller.right',{label:'查看下一张作品'});
    await page.waitForFunction(n=>{
      const el=document.querySelector('.swiper-slide-active');
      return Number(el?.dataset.index)===n && el?.querySelector('img')?.naturalWidth>200;
    },i,{timeout:4500});
  }
  const current = await page.evaluate(()=>{
    const el=document.querySelector('.swiper-slide-active');
    return {host:location.hostname,id:location.pathname.split('/').pop(),index:el.dataset.index,
            src:el.querySelector('img').currentSrc,title:document.title};
  });
  console.log("SOOTA_PREVIEW:"+JSON.stringify(current));
} catch {
  console.log("SOOTA_PREVIEW:null");
} finally {
  if (task.ownership!=="user" && task.ownership!=="agentDelegatedToUser") await task.finish({keep:[]});
}
"""


def xhs_image(url, number):
    p = urlsplit(url)
    note = p.path.rstrip("/").split("/")[-1]
    if (
        p.scheme != "https"
        or p.hostname not in ("www.xiaohongshu.com", "xiaohongshu.com")
        or p.port not in (443, None)
        or p.username is not None
        or not re.fullmatch(r"[a-f0-9]{24}", note)
        or not 1 <= number <= 5
    ):
        raise SourceError("Ego 仅支持小红书完整的图集网址和前五张。")
    binary = shutil.which("ego-browser")
    if not binary:
        raise SourceError("未找到 ego-browser。")
    params = {"url": url, "number": number, "space": "soota-preview-" + uuid.uuid4().hex}
    try:
        proc = subprocess.run(
            [binary, "nodejs"],
            input="const params=" + json.dumps(params) + ";\n" + _PROGRAM,
            text=True,
            capture_output=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise SourceError("Ego 预览超时，请检查浏览器。") from None
    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
        if proc.returncode or not line.startswith("SOOTA_PREVIEW:"):
            continue
        data = json.loads(line.split(":", 1)[1]) or {}
        if (
            data.get("host") in ("www.xiaohongshu.com", "xiaohongshu.com")
            and data.get("id") == note
            and data.get("index") == str(number - 1)
            and (urlsplit(data.get("src", "")).hostname or "").endswith(".xhscdn.com")
        ):
            return data["title"], data["src"]
    raise SourceError("Ego 未显示目标笔记的指定图片。请核对页面或使用 --cover。")
