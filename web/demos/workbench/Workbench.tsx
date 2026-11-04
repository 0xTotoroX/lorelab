/**
 * [INPUT]: React、Lucide、现有 Base UI 封装和内存任务模型。
 * [OUTPUT]: 目录、流程、详情、日志联动的独立可交互工作台。
 * [POS]: 只读示例与模拟运行界面，不连接产品服务。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useReducer, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  BookOpen,
  Check,
  CheckCircle2,
  Circle,
  Clock3,
  FileJson,
  FileText,
  FolderOpen,
  Inbox,
  Link2,
  Menu,
  Moon,
  Network,
  Pause,
  Play,
  RotateCcw,
  ScanText,
  Search,
  Sparkles,
  Sun,
  Terminal,
  X,
  AlertCircle,
} from "lucide-react";
import { Button, Modal } from "../../src/components/ui";
import {
  availableArtifacts,
  initialState,
  reducer,
  statusLabels,
  stepLabels,
  steps,
  stepStatus,
  traceTime,
  type Artifact,
  type RunStatus,
  type StepStatus,
  type Task,
} from "./model";

const icons = [Link2, ScanText, Sparkles, FileText, FolderOpen];
function StatusMark({
  status,
  size = 14,
}: {
  status: StepStatus;
  size?: number;
}) {
  const Icon =
    status === "complete"
      ? CheckCircle2
      : status === "failed"
        ? AlertCircle
        : status === "review"
          ? Clock3
          : status === "paused"
            ? Pause
            : status === "running"
              ? Activity
              : Circle;
  return (
    <Icon
      size={size}
      className={`state-icon is-${status}`}
      aria-hidden="true"
    />
  );
}
function useMotionAllowed() {
  const [allowed, setAllowed] = useState(
    () =>
      !window.matchMedia("(prefers-reduced-motion: reduce)").matches &&
      !document.hidden,
  );
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setAllowed(!mq.matches && !document.hidden);
    mq.addEventListener("change", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      mq.removeEventListener("change", update);
      document.removeEventListener("visibilitychange", update);
    };
  }, []);
  return allowed;
}
function Pipeline({
  task,
  choose,
  preview,
  motion,
}: {
  task: Task;
  choose: (i: number) => void;
  preview: (a: Artifact) => void;
  motion: boolean;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const scroll = scrollRef.current;
    const node = scroll?.querySelector<HTMLElement>(
      `[data-step="${task.selected}"]`,
    );
    if (!scroll || !node) return;
    const area = scroll.getBoundingClientRect(),
      box = node.getBoundingClientRect();
    if (box.left < area.left + 16 || box.right > area.right - 16) {
      scroll.scrollTo({
        left:
          scroll.scrollLeft +
          box.left -
          area.left -
          (area.width - box.width) / 2,
        behavior: motion ? "smooth" : "instant",
      });
    }
  }, [task.selected, task.id, motion]);
  return (
    <div
      ref={scrollRef}
      className="graph-scroll"
      tabIndex={0}
      aria-label="流程画布，可横向滚动"
    >
      <div className="pipeline">
        <svg
          className="pipeline-lines"
          viewBox="0 0 1000 280"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <defs>
            <marker
              id="flow-arrow"
              markerWidth="5"
              markerHeight="5"
              refX="4"
              refY="2.5"
              orient="auto"
            >
              <path d="M0 0 4 2.5 0 5" fill="none" stroke="currentColor" />
            </marker>
          </defs>
          {[0, 1, 2, 3].map((i) => {
            const x = 180 + i * 200,
              d = `M${x} 116 H${x + 40}`;
            const finished = i < task.completed;
            const flowing =
              motion && task.status === "running" && task.active === i + 1;
            return (
              <g key={i} className={finished ? "edge edge-done" : "edge"}>
                <path d={d} markerEnd="url(#flow-arrow)" />
                {flowing && (
                  <circle r="3.5" className="flow-particle">
                    <animateMotion
                      dur="1.2s"
                      repeatCount="indefinite"
                      path={d}
                    />
                  </circle>
                )}
              </g>
            );
          })}
          {steps.map((_, i) => (
            <path
              key={i}
              className={
                i < task.completed ? "artifact-line is-done" : "artifact-line"
              }
              d={`M${100 + i * 200} 173 V207`}
            />
          ))}
        </svg>
        {steps.map((step, i) => {
          const status = stepStatus(task, i),
            Icon = icons[i],
            available = i < task.completed;
          return (
            <div className="node-column" key={step.id}>
              <span className="stage-number">
                <span>{String(i + 1).padStart(2, "0")}</span>
                <span>{step.owner}</span>
              </span>
              <button
                className={`flow-step ${task.selected === i ? "selected" : ""} status-${status}`}
                onClick={() => choose(i)}
                aria-pressed={task.selected === i}
                aria-label={`${step.name}，${stepLabels[status]}`}
                data-step={i}
              >
                <div className="node-symbol">
                  <Icon size={23} />
                  <StatusMark status={status} size={13} />
                </div>
                <strong>{step.name}</strong>
                <span>{stepLabels[status]}</span>
              </button>
              <button
                className={`artifact-chip ${available ? "available" : ""}`}
                disabled={!available}
                onClick={() => preview(task.artifacts[i])}
                aria-label={`预览 ${step.output}${available ? "" : "，尚未生成"}`}
              >
                <FileText size={12} />
                <span>{step.output}</span>
                {available && <ArrowUpRight size={12} />}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
export function Workbench() {
  const [state, dispatch] = useReducer(reducer, undefined, initialState);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [query, setQuery] = useState(""),
    [attention, setAttention] = useState(false);
  const [view, setView] = useState<"flow" | "artifacts">("flow");
  const [follow, setFollow] = useState(true),
    [onlyStep, setOnlyStep] = useState(false);
  const [logId, setLogId] = useState<number | null>(null),
    [preview, setPreview] = useState<Artifact | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const traceRef = useRef<HTMLDivElement>(null),
    searchRef = useRef<HTMLInputElement>(null);
  const motion = useMotionAllowed();
  const task = state.tasks.find((t) => t.id === state.taskId)!;
  const selected = steps[task.selected],
    selectedStatus = stepStatus(task, task.selected);
  const selectedEvent = task.logs.find((l) => l.id === logId);
  const artifacts = availableArtifacts(task);
  const anyRunning = state.tasks.some((t) => t.status === "running");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  useEffect(() => {
    if (!anyRunning) return;
    const interval = window.setInterval(() => dispatch({ type: "tick" }), 1600);
    return () => window.clearInterval(interval);
  }, [anyRunning]);
  useEffect(() => {
    const hidden = () => {
      if (document.hidden) dispatch({ type: "hide" });
    };
    document.addEventListener("visibilitychange", hidden);
    return () => document.removeEventListener("visibilitychange", hidden);
  }, []);
  useEffect(() => {
    if (follow) dispatch({ type: "select-step", step: task.active });
  }, [task.active, task.id, follow]);
  useEffect(() => {
    if (logId === null && traceRef.current)
      traceRef.current.scrollTop = traceRef.current.scrollHeight;
  }, [task.logs.length, task.id, logId]);
  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (
        event.key === "/" &&
        !(
          event.target instanceof HTMLElement &&
          (event.target.matches("input, textarea") ||
            event.target.isContentEditable)
        )
      ) {
        event.preventDefault();
        setSidebarOpen(true);
        searchRef.current?.focus();
      }
      if (event.key === "Escape") setSidebarOpen(false);
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  function choose(step: number, eventId: number | null = null) {
    setFollow(false);
    setLogId(eventId);
    dispatch({ type: "select-step", step });
  }
  function chooseTask(id: string) {
    dispatch({ type: "select-task", id });
    setFollow(false);
    setLogId(null);
    setOnlyStep(false);
    setSidebarOpen(false);
  }
  function primaryAction() {
    const actions: Record<
      RunStatus,
      "start" | "pause" | "resume" | "submit" | "retry" | "reset"
    > = {
      ready: "start",
      running: "pause",
      paused: "resume",
      review: "submit",
      failed: "retry",
      complete: "reset",
    };
    dispatch({ type: actions[task.status] });
    if (task.status === "complete") dispatch({ type: "start" });
    setFollow(true);
    setLogId(null);
  }
  const primaryLabel: Record<RunStatus, string> = {
    ready: "运行示例",
    running: "暂停演示",
    paused: "继续演示",
    review: "提交示例分析",
    failed: "重试采集",
    complete: "重新演示",
  };
  const filteredTasks = state.tasks.filter(
    (t) =>
      (!attention || t.status === "failed" || t.status === "review") &&
      `${t.title} ${t.id} ${t.subtitle}`
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const traces = onlyStep
    ? task.logs.filter((l) => l.step === task.selected)
    : task.logs;
  const pendingCount = state.tasks.filter((t) =>
    ["failed", "review"].includes(t.status),
  ).length;
  const artifact = task.artifacts[task.selected];
  const SelectionIcon = icons[task.selected];
  return (
    <div className="wb-app">
      <header className="wb-header">
        <button
          className="wb-icon mobile-menu"
          aria-label={sidebarOpen ? "关闭任务目录" : "打开任务目录"}
          aria-expanded={sidebarOpen}
          onClick={() => setSidebarOpen(!sidebarOpen)}
        >
          {sidebarOpen ? <X /> : <Menu />}
        </button>
        <div className="wb-brand">
          <span className="wb-mark" aria-hidden="true" />
          <strong>LoreLab</strong>
        </div>
        <span className="header-separator" />
        <span className="header-title">工作台 Demo</span>
        <div className="header-end">
          <button
            className="wb-icon"
            aria-label={`切换为${theme === "dark" ? "浅" : "深"}色主题`}
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>
        </div>
      </header>
      <div className="wb-workspace">
        {sidebarOpen && (
          <button
            className="sidebar-shade"
            aria-label="关闭任务目录"
            onClick={() => setSidebarOpen(false)}
          />
        )}
        <aside
          className={`wb-sidebar ${sidebarOpen ? "sidebar-open" : ""}`}
          aria-label="任务目录"
        >
          <div className="sidebar-heading">
            <h2>任务目录</h2>
          </div>
          <label className="task-search">
            <Search size={15} />
            <input
              ref={searchRef}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜索任务…"
              aria-label="搜索任务"
            />
            <kbd>/</kbd>
          </label>
          <div className="task-filters" aria-label="任务筛选">
            <button
              aria-pressed={!attention}
              onClick={() => setAttention(false)}
            >
              全部 <span>{state.tasks.length}</span>
            </button>
            <button aria-pressed={attention} onClick={() => setAttention(true)}>
              需处理 <span>{pendingCount}</span>
            </button>
          </div>
          <div className="task-list">
            {filteredTasks.map((t) => (
              <div
                className={`task-entry ${t.id === task.id ? "task-current" : ""}`}
                key={t.id}
              >
                <button
                  className="task-choice"
                  aria-pressed={t.id === task.id}
                  onClick={() => chooseTask(t.id)}
                >
                  <span className="task-choice-top">
                    <span className="task-code">{t.id}</span>
                    <StatusMark status={t.status} />
                  </span>
                  <strong>{t.title}</strong>
                  <span className="task-subtitle">{t.subtitle}</span>
                </button>
              </div>
            ))}
            {filteredTasks.length === 0 && (
              <div className="empty-tasks">
                <Search size={20} />
                <p>{query ? "没有匹配的任务" : "暂时没有待处理任务"}</p>
                <button
                  onClick={() => {
                    setQuery("");
                    setAttention(false);
                  }}
                >
                  查看全部任务
                </button>
              </div>
            )}
          </div>
        </aside>
        <main className="wb-main">
          <div className="task-heading">
            <div className="task-title">
              <h1>{task.title}</h1>
              <p>
                <span>{task.source}</span>
                <span className="middle-dot">·</span>
                <span>{task.sourceCount} 份来源</span>
                <span className="middle-dot">·</span>
                <span className={`task-state state-${task.status}`}>
                  <StatusMark status={task.status} />
                  {statusLabels[task.status]}
                </span>
              </p>
            </div>
            <div className="run-actions">
              <button
                className="wb-icon reset-button"
                aria-label="重置当前示例任务"
                onClick={() => {
                  dispatch({ type: "reset" });
                  setLogId(null);
                  setFollow(true);
                }}
              >
                <RotateCcw size={16} />
              </button>
              <Button
                variant={task.status === "running" ? "outline" : "primary"}
                onClick={primaryAction}
              >
                {task.status === "running" ? (
                  <Pause size={15} />
                ) : task.status === "review" ? (
                  <Check size={15} />
                ) : task.status === "failed" ? (
                  <RotateCcw size={15} />
                ) : (
                  <Play size={15} />
                )}
                {primaryLabel[task.status]}
              </Button>
            </div>
          </div>
          <div className="canvas-toolbar">
            <div className="view-tabs" role="group" aria-label="工作台视图">
              <button
                aria-pressed={view === "flow"}
                onClick={() => setView("flow")}
              >
                <Network size={15} />
                流程画布
              </button>
              <button
                aria-pressed={view === "artifacts"}
                onClick={() => setView("artifacts")}
              >
                <FileText size={15} />
                产物<span className="tab-count">{artifacts.length}</span>
              </button>
            </div>
            <button
              className={`follow-button ${follow ? "is-on" : ""}`}
              aria-pressed={follow}
              onClick={() => {
                setFollow(!follow);
                setLogId(null);
              }}
            >
              <Activity size={13} />
              跟随运行
            </button>
          </div>
          <section
            className={`graph-canvas ${view === "artifacts" ? "show-artifacts" : ""}`}
            aria-label={view === "flow" ? "任务流程" : "任务产物"}
          >
            {view === "flow" ? (
              <>
                <div className="canvas-meta">
                  <span>
                    <span className="legend-line" />
                    内容处理流程
                  </span>
                  <span>
                    {task.completed} / {steps.length} 步已完成
                  </span>
                </div>
                <div className="pipeline-center">
                  <Pipeline
                    task={task}
                    choose={choose}
                    preview={setPreview}
                    motion={motion}
                  />
                </div>
              </>
            ) : (
              <div className="artifact-browser">
                <div className="artifact-browser-title">
                  <h2>本次产物</h2>
                  <span>{artifacts.length} 份已生成</span>
                </div>
                {artifacts.length ? (
                  artifacts.map((a) => (
                    <button
                      className="artifact-file"
                      key={a.name}
                      onClick={() => {
                        choose(a.step);
                        setPreview(a);
                      }}
                    >
                      <span className="file-symbol">
                        {a.name.endsWith(".json") ? <FileJson /> : <FileText />}
                      </span>
                      <span>
                        <strong>{a.name}</strong>
                        <small>{a.summary}</small>
                      </span>
                      <span className="artifact-kind">{a.kind}</span>
                      <ArrowUpRight size={16} />
                    </button>
                  ))
                ) : (
                  <div className="artifact-empty">
                    <Inbox size={32} />
                    <h3>产物会出现在这里</h3>
                    <p>运行示例后，逐步生成来源、原文和笔记。</p>
                    <Button onClick={primaryAction}>
                      <Play size={14} />
                      {primaryLabel[task.status]}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </section>
          <section className="trace-panel" aria-label="执行记录">
            <div className="trace-heading">
              <h2>
                <Terminal size={15} />
                执行记录
              </h2>
              <button
                className="trace-filter"
                aria-pressed={onlyStep}
                onClick={() => setOnlyStep(!onlyStep)}
              >
                <span className="check-mini">
                  {onlyStep && <Check size={10} />}
                </span>
                仅此步骤
              </button>
            </div>
            <div className="trace-scroll" ref={traceRef}>
              <table>
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>步骤</th>
                    <th>事件</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  {traces.map((l) => (
                    <tr
                      key={l.id}
                      className={`${l.step === task.selected ? "trace-related" : ""} ${l.id === logId ? "trace-selected" : ""}`}
                      onClick={() => choose(l.step, l.id)}
                    >
                      <td className="mono">{traceTime(l.id)}</td>
                      <td>{steps[l.step].owner}</td>
                      <td>
                        <button
                          className="trace-message"
                          onClick={() => choose(l.step, l.id)}
                          aria-label={`查看事件：${l.message}`}
                        >
                          {l.message}
                          <ArrowUpRight size={12} />
                        </button>
                      </td>
                      <td>
                        <span className={`log-level level-${l.level}`}>
                          {l.level === "success"
                            ? "完成"
                            : l.level === "error"
                              ? "错误"
                              : l.level === "warning"
                                ? "待处理"
                                : "信息"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!traces.length && (
                <div className="trace-empty">这个步骤还没有执行记录。</div>
              )}
            </div>
          </section>
        </main>
        <aside className="wb-inspector" aria-label="节点详情">
          <div className="inspector-heading">
            <h2>节点详情</h2>
            <span className="mono">
              {String(task.selected + 1).padStart(2, "0")} / 05
            </span>
          </div>
          <div className="inspector-scroll">
            <div className="inspector-symbol">
              <SelectionIcon size={27} />
              <span>{selected.owner}</span>
            </div>
            <h2 className="selected-title">{selected.name}</h2>
            <div className={`inspector-status status-${selectedStatus}`}>
              <StatusMark status={selectedStatus} />
              {stepLabels[selectedStatus]}
            </div>
            <p className="node-description">{selected.description}</p>
            <dl className="node-io">
              <div>
                <dt>输入</dt>
                <dd>
                  {task.selected === 0
                    ? `${task.sourceCount} 份示例收藏`
                    : selected.input}
                </dd>
              </div>
              <div>
                <dt>输出</dt>
                <dd>{selected.result}</dd>
              </div>
            </dl>
            {task.selected === task.active && task.status === "failed" && (
              <div className="action-notice failure-notice">
                <AlertCircle size={16} />
                <strong>正文获取超时</strong>
                <p>已完成的来源步骤保留。可以从采集处继续。</p>
                <Button onClick={primaryAction}>
                  <RotateCcw size={14} />
                  重试采集
                </Button>
              </div>
            )}
            {task.selected === 2 && task.status === "review" && (
              <div className="action-notice review-notice">
                <BookOpen size={16} />
                <strong>原文就绪，等待分析提交</strong>
                <p>先查看预先编写的分析示例，再提交并继续演示。</p>
                <Button onClick={() => setPreview(task.artifacts[2])}>
                  <FileJson size={14} />
                  查看示例分析
                </Button>
              </div>
            )}
            <div className="inspector-section">
              <h3>步骤产物</h3>
              {task.selected < task.completed ? (
                <button
                  className="inspector-artifact"
                  onClick={() => setPreview(artifact)}
                >
                  <FileText size={17} />
                  <span>
                    <strong>{artifact.name}</strong>
                    <small>{artifact.kind} · 示例内容</small>
                  </span>
                  <ArrowUpRight size={14} />
                </button>
              ) : (
                <div className="pending-artifact">
                  <FileText size={17} />
                  <span>
                    <strong>{artifact.name}</strong>
                    <small>完成此步骤后生成</small>
                  </span>
                </div>
              )}
            </div>
            {selectedEvent && (
              <div className="inspector-section event-detail">
                <h3>
                  所选事件{" "}
                  <span className="mono">{traceTime(selectedEvent.id)}</span>
                </h3>
                <strong>{selectedEvent.message}</strong>
                <p>{selectedEvent.detail}</p>
              </div>
            )}
          </div>
        </aside>
      </div>
      <footer className="wb-footer">
        <span>模拟运行 · 未连接真实服务</span>
      </footer>
      <span className="sr-only" role="status">
        {task.title}：{statusLabels[task.status]}，当前步骤
        {steps[task.active].name}
      </span>
      <Modal
        open={!!preview}
        close={() => setPreview(null)}
        title={preview?.name ?? "产物预览"}
        description="预先编写的示例内容"
        wide
      >
        <div className="artifact-preview">
          <pre>{preview?.content}</pre>
        </div>
        <div className="preview-actions">
          <Button onClick={() => setPreview(null)}>关闭预览</Button>
        </div>
      </Modal>
    </div>
  );
}
