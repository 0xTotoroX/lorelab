/**
 * [INPUT]: 网页悬浮操作区、视口尺寸、上次位置和页内鼠标方向
 * [OUTPUT]: 四边吸附、位置记忆、展开按钮避边和眼睛跟随
 * [POS]: 网页内容脚本的悬浮布局
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */

type Point = { x: number; y: number };
const positionKey = 'lorelabSummaryPosition';
const inset = 6;
const gap = 8;
const snapDistance = 18;
const defaultPosition = { x: 1, y: .72 };
const clamp = (value: number, max: number) => Math.max(0, Math.min(max, value));

function fraction(offset: number, range: number, snap: boolean): number {
  if (snap && offset <= snapDistance) return 0;
  if (snap && range - offset <= snapDistance) return 1;
  return clamp(offset / range, 1);
}

function storedPoint(value: unknown): Point | undefined {
  const point = value as Point | undefined;
  if (point && Number.isFinite(point.x) && Number.isFinite(point.y)) {
    return { x: clamp(point.x, 1), y: clamp(point.y, 1) };
  }
}

/** 视线与菜单独立。贴边时眼睛会向内移动，按两只眼睛实际位置计算方向。 */
export function initDockGaze(dock: HTMLElement, signal: AbortSignal) {
  const trigger = dock.querySelector<HTMLButtonElement>('#dock-trigger')!;
  const [left, right] = trigger.querySelectorAll<HTMLElement>('.eye');
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  let pointer: Point | undefined;
  let center: Point | undefined;
  let frame: number | undefined;

  function reset() {
    if (frame !== undefined) cancelAnimationFrame(frame);
    frame = undefined;
    pointer = undefined;
    center = undefined;
    trigger.style.removeProperty('--look');
    delete trigger.dataset.tracking;
  }

  function update() {
    frame = undefined;
    if (!pointer || !dock.isConnected || dock.dataset.dragging || reduced.matches) return reset();
    // 鼠标移动不改变眼位。只在换位置或收展结束后测量，避免每帧同步网页布局。
    if (!center) {
      const a = left.getBoundingClientRect();
      const b = right.getBoundingClientRect();
      center = { x: (a.left + b.right) / 2, y: (a.top + b.bottom) / 2 };
    }
    const x = pointer.x - center.x;
    const y = pointer.y - center.y;
    const scale = 2.6 / Math.max(20, Math.hypot(x, y));
    const look = `${(x * scale).toFixed(1)}px ${(y * scale).toFixed(1)}px`;
    if (trigger.style.getPropertyValue('--look') !== look) trigger.style.setProperty('--look', look);
    if (!trigger.dataset.tracking) trigger.dataset.tracking = 'true';
  }

  function schedule() {
    if (pointer && frame === undefined) frame = requestAnimationFrame(update);
  }

  function reposition() {
    center = undefined;
    schedule();
  }

  window.addEventListener('pointermove', event => {
    if (event.pointerType !== 'mouse' || reduced.matches || !dock.isConnected || document.hidden) return;
    if (dock.dataset.dragging || (!dock.dataset.edge && dock.dataset.expanded !== 'true')) {
      if (pointer) reset();
      return;
    }
    pointer = { x: event.clientX, y: event.clientY };
    schedule();
  }, { capture: true, passive: true, signal });
  dock.addEventListener('transitionend', event => {
    if (event.target === dock && event.propertyName === 'translate') reposition();
  }, { signal });
  const position = new MutationObserver(reposition);
  position.observe(dock, { attributeFilter: ['style', 'data-edge'] });
  signal.addEventListener('abort', () => position.disconnect(), { once: true });
  window.addEventListener('resize', reposition, { signal });
  window.addEventListener('blur', reset, { signal });
  document.addEventListener('mouseleave', reset, { signal });
  document.addEventListener('visibilitychange', reset, { signal });
  reduced.addEventListener('change', reset, { signal });
  signal.addEventListener('abort', reset, { once: true });
  return reset;
}

export function initDockPosition(dock: HTMLElement, collapse: () => void, signal: AbortSignal) {
  const trigger = dock.querySelector<HTMLButtonElement>('#dock-trigger')!;
  const bar = dock.querySelector<HTMLElement>('#dock-bar')!;
  const menu = dock.querySelector<HTMLElement>('#dock-more')!;
  const commands = bar.querySelector<HTMLElement>('.dock-commands')!;
  dock.style.setProperty('--dock-edge-inset', `${inset}px`);
  dock.style.setProperty('--dock-gap', `${gap}px`);
  let saved: Point | undefined;
  let drag: { id: number; start: Point; origin: Point } | undefined;
  let moved = false;

  function layout(point = saved ?? defaultPosition) {
    const size = trigger.offsetWidth;
    const width = window.innerWidth - inset * 2;
    const height = window.innerHeight - inset * 2;
    const x = Math.max(0, point.x * (width - size));
    const y = Math.max(0, point.y * (height - size));
    dock.style.left = `${inset + x}px`;
    dock.style.top = `${inset + y}px`;
    // 角落只朝一条边收起，眼睛随可见区域内移。
    if (point.x === 0) dock.dataset.edge = 'left';
    else if (point.x === 1) dock.dataset.edge = 'right';
    else if (point.y === 0) dock.dataset.edge = 'top';
    else if (point.y === 1) dock.dataset.edge = 'bottom';
    else delete dock.dataset.edge;
    // 首次悬停前就确定方向，避免读尺寸时提前显示按钮。拖动中只移动煤球。
    if (drag) return;

    const barX = clamp(x + (size - bar.offsetWidth) / 2, width - bar.offsetWidth);
    const above = y - gap;
    const below = height - y - size - gap;
    const placeAbove = above >= commands.scrollHeight || above >= below;
    const available = Math.max(0, placeAbove ? above : below);
    bar.style.maxHeight = `${available}px`;
    const barY = placeAbove ? above - bar.offsetHeight : y + size + gap;
    bar.style.left = `${barX - x}px`;
    bar.style.top = `${barY - y}px`;
    dock.dataset.inward = x + size / 2 >= width / 2 ? 'left' : 'right';
    if (!menu.hidden) {
      const center = barY + bar.offsetHeight / 2;
      menu.style.top = `${clamp(center - menu.offsetHeight / 2, height - menu.offsetHeight) - y}px`;
    }
    // 滚动菜单里的按钮位置不固定，空间不足时直接显示操作区。
    dock.dataset.direction = commands.scrollHeight > commands.clientHeight ? 'scroll' : placeAbove ? 'up' : 'down';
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
    saved = position(event, true);
    if (!signal.aborted && chrome.runtime?.id) {
      void chrome.storage.local.set({ [positionKey]: saved }).catch(() => {});
    }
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

  window.addEventListener('resize', () => { if (!drag) layout(); }, { signal });
  const onChange: Parameters<typeof chrome.storage.onChanged.addListener>[0] = (changes, area) => {
    if (area !== 'local' || !(positionKey in changes)) return;
    saved = storedPoint(changes[positionKey].newValue);
    if (!drag) layout();
  };
  chrome.storage.onChanged.addListener(onChange);
  signal.addEventListener('abort', () => {
    if (chrome.runtime?.id) chrome.storage.onChanged.removeListener(onChange);
  }, { once: true });
  void chrome.storage.local.get(positionKey).then((data) => {
    if (signal.aborted) return;
    saved ??= storedPoint(data[positionKey]);
    if (!drag) layout();
  }).catch(() => {});
  return () => { if (!drag) layout(); };
}
