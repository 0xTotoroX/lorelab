/**
 * [INPUT]: 只读步骤、已核对的流程衔接与步骤登记的产物名称。
 * [OUTPUT]: 紧凑的连线节点画布；选中步骤与父级执行记录联动。
 * [POS]: 运行观测流程区；共享主题，不补造阶段或运行动画。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useId, useRef, type CSSProperties } from 'react';
import { Activity, AlertCircle, CheckCircle2, Circle, Clock3, Code2, FileOutput, FileText, FolderOpen,
  Images, Link2, ScanText, Sparkles, Workflow } from 'lucide-react';
import { Button } from '../../components/ui';
import type { RunDetail, RunStatus } from './model';

export function StatusMark({ status, size = 18 }: { status: RunStatus; size?: number }) {
  const Icon = status === 'complete' ? CheckCircle2 : status === 'failed' || status === 'attention' ? AlertCircle
    : status === 'running' ? Activity : status === 'waiting' ? Clock3 : Circle;
  return <Icon size={size} className={`run-state-icon is-${status}`} aria-hidden="true" />;
}
const symbols: Record<string, typeof Workflow> = {
  inputs: Link2, native: Code2, media: FolderOpen, content: ScanText, images: Images,
  data: Code2, 'subtitle-export': FileOutput, 'analysis-request': FileText, analysis: Sparkles,
  render: FileText, export: FileOutput,
};
// SVG 连线与 HTML 节点共用纵向尺寸，收紧留白时保持箭头对齐。
const nodeTop = 12, nodeHeight = 136, nodeBottom = nodeTop + nodeHeight;
const nodeCenter = nodeTop + nodeHeight / 2, outputTop = nodeBottom + 24;

export function RunPipeline({ task, selectedId, detailsOpen, onChoose }: {
  task: RunDetail; selectedId: string; detailsOpen: boolean; onChoose: (id: string) => void;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const markerId = `run-arrow-${useId().replace(/:/g, '')}`;
  const positions = new Map(task.steps.map((step, index) => [step.id, index]));
  const branches = task.connections.filter(edge => positions.get(edge.to)! !== positions.get(edge.from)! + 1);
  const height = task.steps.some(step => step.artifacts.length > 0) ? outputTop + 24 : nodeBottom + 12;
  useEffect(() => {
    const area = scrollRef.current;
    if (!area) return;
    const reveal = () => {
      const node = area.querySelector<HTMLElement>('[aria-pressed="true"]');
      if (!node || area.scrollWidth <= area.clientWidth) return;
      const box = node.getBoundingClientRect(), frame = area.getBoundingClientRect();
      if (box.left < frame.left || box.right > frame.right) {
        area.scrollTo({ left: area.scrollLeft + box.left - frame.left - (frame.width - box.width) / 2, behavior: 'instant' });
      }
    };
    reveal();
    const observer = new ResizeObserver(reveal);
    observer.observe(area);
    return () => observer.disconnect();
  }, [selectedId, task.steps.length]);

  return <div className="run-canvas" ref={scrollRef} tabIndex={0} role="region" aria-label="运行流程画布，可横向滚动"
    style={{ '--run-branch-space': `${Math.max(12, branches.length * 16)}px` } as CSSProperties}>
    <div className="run-pipeline" style={{ '--run-columns': task.steps.length, '--run-pipeline-height': `${height}px`,
      '--run-node-top': `${nodeTop}px`, '--run-node-height': `${nodeHeight}px`, '--run-output-top': `${outputTop}px` } as CSSProperties}>
      <svg className="run-connections" viewBox={`0 0 ${task.steps.length * 220} ${height}`} preserveAspectRatio="none" aria-hidden="true">
        <defs>{['', '-active'].map(suffix => <marker key={suffix} id={`${markerId}${suffix}`} markerWidth="6" markerHeight="7" refX="5" refY="3.5" orient="auto">
          <path d="M1 1 5 3.5 1 6" fill="none" stroke={`var(--run-edge${suffix})`} strokeWidth="1.5" />
        </marker>)}</defs>
        {task.connections.map(edge => {
          const from = positions.get(edge.from)!, to = positions.get(edge.to)!;
          const start = from * 220 + 198, end = to * 220 + 22;
          const lane = -4 - branches.indexOf(edge) * 16;
          const route = to === from + 1 ? `M${start} ${nodeCenter} H${end - 2}`
            : `M${start} ${nodeCenter} h8 q6 0 6 -6 V${lane + 6} q0 -6 6 -6 H${end - 20} q6 0 6 6 V${nodeCenter - 6} q0 6 6 6 h6`;
          const related = edge.from === selectedId || edge.to === selectedId;
          return <path key={`${edge.from}:${edge.to}`} d={route} markerEnd={`url(#${markerId}${related ? '-active' : ''})`}
            data-run-from={edge.from} data-run-to={edge.to}
            className={`run-edge ${related ? 'is-related' : ''}`} />;
        })}
        {task.steps.map((step, index) => step.artifacts.length > 0 && <path key={step.id}
          className="run-output-link" d={`M${index * 220 + 110} ${nodeBottom} V${outputTop - 4}`} />)}
      </svg>
      {task.steps.map(step => {
        const Icon = symbols[step.id] ?? Workflow;
        return <div className="run-node-column" key={step.id}>
          <Button variant="ghost" className={`run-step ${selectedId === step.id ? 'selected' : ''} status-${step.status}`}
            onClick={() => onChoose(step.id)} aria-pressed={selectedId === step.id}
            aria-expanded={detailsOpen && selectedId === step.id}
            aria-controls={detailsOpen && selectedId === step.id ? 'run-step-details' : undefined}
            aria-label={`${step.name}，${step.statusLabel}`}>
            <span className="run-step-symbol"><Icon size={28} aria-hidden="true" /><StatusMark status={step.status} size={18} /></span>
            <strong>{step.name}</strong><span className="run-step-status">{step.statusLabel}</span>
          </Button>
          {step.artifacts.length > 0 && <div className="run-node-output" title={step.artifacts.join('\n')}>
            <FileText size={15} aria-hidden="true" /><span>{step.artifacts[0]}</span>
            {step.artifactCount > 1 && <span>+{step.artifactCount - 1}</span>}
          </div>}
        </div>;
      })}
    </div>
  </div>;
}
