/**
 * [INPUT]: 当前服务、真实设置草稿、本机入口、暂停选择与主题。
 * [OUTPUT]: 可键盘操作的连接关系图，静态 SVG + 少量 Canvas 光点。
 * [POS]: 已有配置关系的流光示意，不代表任务运行或账号连通性。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Pause, Play } from 'lucide-react';
import { Button } from '../components/ui';
import { curvePath, curvePoint, flowGeometry, type Curve } from './flow-geometry';
import type { Category } from './model';
import { connectionStates, localTool, providers, type ServiceId } from './connections';
import type { SettingsStore } from './use-settings';

type Track = Curve & { active: boolean };
export function FlowMap({ theme, store, selected, select, navigate, paused, setPaused }: {
  theme: 'dark' | 'light'; store: SettingsStore; selected: ServiceId; select: (id: ServiceId) => void;
  navigate: (category: Category) => void; paused: boolean; setPaused: (value: boolean) => void;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const clock = useRef(0);
  const [width, setWidth] = useState(() => Math.max(280, Math.min(840, window.innerWidth - 36)));
  const [reduced, setReduced] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [inView, setInView] = useState(true);
  const [visible, setVisible] = useState(!document.hidden);
  const geometry = useMemo(() => flowGeometry(width), [width]);
  const connections = connectionStates(store);
  const sootaAvailable = !!store.data && localTool(store.data, 'Soota');
  const allowed = (id: ServiceId) => connections[id].enabled && (id === 'Cubox' || id === '幕布' || sootaAvailable);
  const sourcesEnabled = providers.some(provider => allowed(provider.id));
  const inputEnabled = sourcesEnabled || allowed('Cubox');
  const tracks: Track[] = geometry.curves.map(curve => ({ ...curve,
    active: curve.service ? allowed(curve.service) && (curve.service !== '幕布' || inputEnabled) : curve.from === 'soota' ? sourcesEnabled : inputEnabled,
  }));
  const trackSignature = tracks.map(t => t.active).join('|');
  const trackRef = useRef(tracks); trackRef.current = tracks;
  const running = !paused && !reduced && inView && visible;

  useLayoutEffect(() => {
    const element = stage.current!;
    const resize = () => { const next = element.getBoundingClientRect().width; if (next > 0) setWidth(next); };
    resize();
    const sizeObserver = new ResizeObserver(resize); sizeObserver.observe(element);
    const viewObserver = typeof IntersectionObserver !== 'undefined'
      ? new IntersectionObserver(entries => setInView(entries[0]?.isIntersecting ?? true), { threshold: .05 }) : null;
    viewObserver?.observe(element);
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const motionChange = () => setReduced(media.matches);
    const visibilityChange = () => setVisible(!document.hidden);
    media.addEventListener('change', motionChange);
    document.addEventListener('visibilitychange', visibilityChange);
    window.addEventListener('resize', resize);
    return () => {
      sizeObserver.disconnect(); viewObserver?.disconnect();
      media.removeEventListener('change', motionChange);
      document.removeEventListener('visibilitychange', visibilityChange);
      window.removeEventListener('resize', resize);
    };
  }, []);

  useEffect(() => {
    const layer = canvas.current!;
    const context = layer.getContext('2d');
    if (!context) return; // SVG tracks and buttons remain fully functional.
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    layer.width = Math.round(width * ratio); layer.height = geometry.height * ratio;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const tokens = getComputedStyle(stage.current!);
    const blue = tokens.getPropertyValue('--flow-particle').trim();
    const cyan = tokens.getPropertyValue('--flow-particle-alt').trim();
    let raf = 0, previous = 0;
    function paint(time: number) {
      context!.clearRect(0, 0, width, geometry.height);
      trackRef.current.forEach((track, index) => {
        if (!track.active) return;
        // Illustrate allowed configuration routes, never claim live task activity.
        for (let p = 0; p < 2; p++) {
          const t = (time / (4700 + (index % 3) * 620) + index * .137 + p * .5) % 1;
          const head = curvePoint(track, t), tail = curvePoint(track, Math.max(0, t - .055));
          const color = (index + p) % 2 ? cyan : blue;
          context!.globalAlpha = .82; context!.strokeStyle = color;
          context!.lineWidth = 1.5; context!.lineCap = 'round';
          context!.beginPath(); context!.moveTo(tail.x, tail.y); context!.lineTo(head.x, head.y); context!.stroke();
          context!.globalAlpha = .1; context!.fillStyle = color;
          context!.beginPath(); context!.arc(head.x, head.y, 7, 0, Math.PI * 2); context!.fill();
          context!.globalAlpha = 1;
          context!.beginPath(); context!.arc(head.x, head.y, 2.1, 0, Math.PI * 2); context!.fill();
        }
      });
      context!.globalAlpha = 1;
    }
    function frame(now: number) {
      if (previous) clock.current += Math.min(now - previous, 40);
      previous = now; paint(clock.current);
      raf = requestAnimationFrame(frame);
    }
    paint(clock.current);
    if (running) raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); context.clearRect(0, 0, width, geometry.height); };
  }, [width, geometry.height, trackSignature, running, theme]);

  return <section className="flow-map" data-od-id="connection-flow" aria-labelledby="flow-title">
    <header className="flow-map-heading"><h2 id="flow-title" data-od-id="flow-title">连接流向</h2><div className="flow-map-controls">
      <Button variant="ghost" className="icon-button" onClick={() => setPaused(!paused)} aria-label={paused ? '继续流动' : '暂停流动'} aria-pressed={paused} title={reduced ? '系统已减少动效；此开关不影响配置操作' : paused ? '继续光点流动' : '暂停光点流动'}>{paused ? <Play size={14} /> : <Pause size={14} />}</Button>
    </div></header>
    <div className="flow-lanes" aria-hidden="true"><span>来源</span><span>采集</span><span>核验</span><span>交付</span></div>
    <div ref={stage} className="flow-stage" style={{ height: geometry.height }} data-compact={geometry.compact} data-motion={reduced ? 'reduced' : running ? 'running' : 'paused'}>
      <svg className="flow-tracks" viewBox={`0 0 ${width} ${geometry.height}`} aria-hidden="true" focusable="false">
        {tracks.map(t => <path key={t.id} d={curvePath(t)} className={`flow-track ${t.active ? 'is-enabled' : ''}`} data-flow-edge={t.id} data-active={t.active} />)}
      </svg>
      <canvas ref={canvas} className="flow-particles" aria-hidden="true" />
      {geometry.nodes.map(node => {
        const connection = node.service ? connections[node.service] : null;
        const caption = connection ? connection.caption : node.detail;
        return <Button key={node.id} variant="ghost" className={`flow-node ${node.service === selected ? 'is-selected' : ''} ${node.id === 'lorelab' || node.id === 'soota' ? 'is-core' : ''}`}
          style={{ left: node.x, top: node.y, width: node.width }}
          onClick={() => node.service ? select(node.service) : node.category && navigate(node.category)}
          aria-label={node.service ? `选择连接 ${node.service}` : `${node.label}：打开${node.category === 'capture' ? '采集与费用' : '文件与规则'}`}
          aria-pressed={node.service ? node.service === selected : undefined}
          data-od-id={`flow-node-${node.id.toLowerCase()}`}>
          <strong>{node.label}</strong><small>{caption}</small>
        </Button>;
      })}
    </div>
    <footer className="flow-map-caption"><span>连线表示配置关系，账号状态未检测。{store.changes.length > 0 && ' 当前预览包含未保存修改。'}</span><span className="motion-status" role="status">{reduced ? '减少动效 · 静态' : paused ? '流动已暂停' : '流向示意'}</span></footer>
  </section>;
}
