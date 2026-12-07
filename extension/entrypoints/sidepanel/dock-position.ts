/**
 * [INPUT]: 悬浮操作区、当前视图及侧栏可用尺寸
 * [OUTPUT]: 小煤球拖动、四边吸附位置、视图位置记忆和按钮列避让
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
  const commands = bar.querySelector<HTMLElement>('.dock-commands')!;
  dock.style.setProperty('--dock-edge-inset', `${inset}px`);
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
    // 角落只朝一条边收起，保持半颗煤球可见。
    if (point?.x === 0) dock.dataset.edge = 'left';
    else if (point?.x === 1) dock.dataset.edge = 'right';
    else if (point?.y === 0) dock.dataset.edge = 'top';
    else if (point?.y === 1) dock.dataset.edge = 'bottom';
    else delete dock.dataset.edge;
    if (dock.dataset.expanded !== 'true') return;

    const barX = clamp(x + (size - bar.offsetWidth) / 2, width - bar.offsetWidth);
    const above = y - gap;
    const below = height - y - size - gap;
    const placeAbove = above >= commands.scrollHeight || above >= below;
    bar.style.maxHeight = Math.max(0, placeAbove ? above : below) + 'px';
    const barY = placeAbove ? above - bar.offsetHeight : y + size + gap;
    bar.style.left = barX - x + 'px';
    bar.style.top = barY - y + 'px';
    bar.style.transformOrigin = (x + size / 2 - barX) + 'px ' + (y + size / 2 - barY) + 'px';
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
