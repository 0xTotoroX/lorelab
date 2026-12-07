/**
 * [INPUT]: 悬浮操作区、当前视图及侧栏可用尺寸
 * [OUTPUT]: 小煤球拖动、四边吸附、视图位置记忆和双排操作区避让
 * [POS]: sidepanel 的悬浮布局，展开与键盘状态由 main 管理
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

type Point = { x: number; y: number };
const summaryKey = 'lorelabSummaryPosition';
const chatKey = 'lorelabChatPosition';
const inset = 6;
const gap = 8;
const snapDistance = 18;
const clamp = (value: number, max: number) => Math.max(0, Math.min(max, value));

function fraction(offset: number, range: number, snap: boolean): number {
  if (snap && offset <= snapDistance) return 0;
  if (snap && range - offset <= snapDistance) return 1;
  return clamp(offset / range, 1);
}

export function initDockPosition(dock: HTMLElement, collapse: () => void) {
  const trigger = dock.querySelector<HTMLButtonElement>('#dock-trigger')!;
  const bar = dock.querySelector<HTMLElement>('#dock-bar')!;
  const summaryRow = bar.querySelector<HTMLElement>('.dock-bar-inner')!;
  const menu = dock.querySelector<HTMLElement>('#engine-menu')!;
  const toggle = dock.querySelector<HTMLElement>('#engine-toggle-btn')!;
  const saved: Record<string, Point> = {};
  let key = summaryKey;
  let drag: { id: number; start: Point; origin: Point } | undefined;
  let moved = false;

  function layout(point = saved[key]) {
    const size = trigger.offsetWidth;
    const width = window.innerWidth - inset * 2;
    const height = window.innerHeight - inset * 2;
    const x = point ? point.x * (width - size) : width - size - 10;
    const y = point ? point.y * (height - size)
      : key === chatKey ? (height - size) * .58 : height - size - 10;
    dock.style.left = inset + Math.max(0, x) + 'px';
    dock.style.top = inset + Math.max(0, y) + 'px';
    if (dock.dataset.expanded !== 'true') return;

    // 贴边时向内展开。自由停放、左右都放不下时，改用上方或下方。
    const right = x + size + gap;
    const left = x - bar.offsetWidth - gap;
    const below = y < (height - size) / 2;
    const stacked = left < 0 && right + bar.offsetWidth > width;
    const barX = stacked
      ? clamp(x + (size - bar.offsetWidth) / 2, width - bar.offsetWidth)
      : left >= 0 ? left : right;
    bar.dataset.align = barX < x ? 'end' : 'start';
    const barHeight = bar.offsetHeight;
    const targetY = stacked
      ? below ? y + size + gap : y - barHeight - gap
      : y - summaryRow.offsetTop;
    const barY = clamp(targetY, height - barHeight);
    bar.style.left = barX - x + 'px';
    bar.style.top = barY - y + 'px';
    bar.style.transformOrigin = (x + size / 2 - barX) + 'px ' + (y + size / 2 - barY) + 'px';
    if (menu.hidden) return;

    const center = barX + toggle.offsetLeft + toggle.offsetWidth / 2;
    menu.style.left = clamp(center - menu.offsetWidth / 2, width - menu.offsetWidth) - x + 'px';
    const aboveEdge = Math.min(barY, y) - gap;
    const belowEdge = Math.max(barY + barHeight, y + size) + gap;
    const spaceBelow = height - belowEdge;
    // 菜单绕开两排控件。上下堆叠时沿操作区方向展开，方便鼠标移入。
    const menuBelow = stacked ? below : spaceBelow > aboveEdge;
    menu.style.maxHeight = Math.max(0, menuBelow ? spaceBelow : aboveEdge) + 'px';
    menu.style.top = (menuBelow ? belowEdge : aboveEdge - menu.offsetHeight) - y + 'px';
    menu.dataset.below = String(menuBelow);
  }

  function position(event: PointerEvent, snap: boolean): Point {
    const { start, origin } = drag!;
    const margin = inset * 2 + trigger.offsetWidth;
    return {
      x: fraction(origin.x + event.clientX - start.x, Math.max(1, window.innerWidth - margin), snap),
      y: fraction(origin.y + event.clientY - start.y, Math.max(1, window.innerHeight - margin), snap),
    };
  }

  trigger.addEventListener('pointerdown', (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    moved = false;
    drag = {
      id: event.pointerId,
      start: { x: event.clientX, y: event.clientY },
      origin: { x: dock.offsetLeft - inset, y: dock.offsetTop - inset },
    };
    trigger.setPointerCapture(event.pointerId);
  });
  trigger.addEventListener('pointermove', (event) => {
    if (event.pointerId !== drag?.id) return;
    if (!moved) {
      if (Math.hypot(event.clientX - drag.start.x, event.clientY - drag.start.y) < 5) return;
      moved = true;
      dock.dataset.dragging = 'true';
      collapse();
    }
    layout(position(event, false));
  });
  trigger.addEventListener('pointerup', (event) => {
    if (event.pointerId !== drag?.id || !moved) return;
    saved[key] = position(event, true);
    void chrome.storage.local.set({ [key]: saved[key] }).catch(() => {});
  });
  trigger.addEventListener('lostpointercapture', (event) => {
    if (event.pointerId !== drag?.id) return;
    drag = undefined;
    delete dock.dataset.dragging;
    layout();
  });
  trigger.addEventListener('click', (event) => {
    if (moved && event.detail) event.stopImmediatePropagation();
  }, true);

  window.addEventListener('resize', () => layout());
  function restore(name: string, value: unknown) {
    const point = value as Point | undefined;
    if (point && Number.isFinite(point.x) && Number.isFinite(point.y)) {
      saved[name] = { x: clamp(point.x, 1), y: clamp(point.y, 1) };
    }
  }
  const keys = [chatKey, summaryKey];
  void chrome.storage.local.get(keys).then((data) => {
    for (const name of keys) {
      if (!saved[name]) restore(name, data[name]);
    }
    if (!drag) layout();
  }).catch(() => {});
  chrome.storage.onChanged?.addListener((changes, area) => {
    if (area !== 'local') return;
    for (const name of keys) {
      if (name in changes) restore(name, changes[name].newValue);
    }
    if (!drag && key in changes) layout();
  });
  return (chat: boolean) => {
    if (drag) return;
    key = chat ? chatKey : summaryKey;
    layout();
  };
}
