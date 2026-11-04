/**
 * [INPUT]: 现有配置台的主题、布局与共享控件，以及独立内存任务模型。
 * [OUTPUT]: 精简运行观测视图；流程、状态、日志与按需展开的详情联动。
 * [POS]: 独立 Demo，不连接真实服务，不修改正式配置台。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useReducer, useRef, useState } from "react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  Circle,
  Clock3,
  FileText,
  Moon,
  Pause,
  Play,
  RotateCcw,
  Sun,
  X,
} from "lucide-react";
import { Button, Modal, SwitchField } from "../../src/components/ui";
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

function StatusMark({
  status,
  size = 18,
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
      className={`run-state-icon is-${status}`}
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
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setAllowed(!query.matches && !document.hidden);
    query.addEventListener("change", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      query.removeEventListener("change", update);
      document.removeEventListener("visibilitychange", update);
    };
  }, []);
  return allowed;
}
function Pipeline({
  task,
  expanded,
  choose,
  motion,
}: {
  task: Task;
  expanded: boolean;
  choose: (step: number) => void;
  motion: boolean;
}) {
  return (
    <div className="run-pipeline" aria-label="运行流程">
      <svg
        className="run-connections"
        viewBox="0 0 1000 80"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {[0, 1, 2, 3].map((i) => {
          const path = `M${130 + i * 200} 24 H${270 + i * 200}`;
          const flowing =
            motion && task.status === "running" && task.active === i + 1;
          return (
            <g
              key={i}
              className={i < task.completed ? "run-edge completed" : "run-edge"}
            >
              <path d={path} />
              {flowing && (
                <circle r="3">
                  <animateMotion
                    dur="1.2s"
                    repeatCount="indefinite"
                    path={path}
                  />
                </circle>
              )}
            </g>
          );
        })}
      </svg>
      {steps.map((step, i) => {
        const status = stepStatus(task, i);
        return (
          <Button
            key={step.id}
            variant="ghost"
            className={`run-step ${task.selected === i ? "selected" : ""} status-${status}`}
            onClick={() => choose(i)}
            aria-pressed={task.selected === i}
            aria-expanded={expanded && task.selected === i}
            aria-controls={
              expanded && task.selected === i ? "run-step-details" : undefined
            }
            aria-label={`${step.name}，${stepLabels[status]}`}
            title={stepLabels[status]}
            data-step={i}
          >
            <span className="run-step-symbol">
              <StatusMark status={status} size={22} />
            </span>
            <span>{step.name}</span>
          </Button>
        );
      })}
    </div>
  );
}
export function Workbench() {
  const [state, dispatch] = useReducer(reducer, undefined, initialState);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [follow, setFollow] = useState(true);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [onlyStep, setOnlyStep] = useState(false);
  const [logId, setLogId] = useState<number | null>(null);
  const [preview, setPreview] = useState<Artifact | null>(null);
  const traceRef = useRef<HTMLDivElement>(null);
  const motion = useMotionAllowed();
  const task = state.tasks.find((t) => t.id === state.taskId)!;
  const selected = steps[task.selected];
  const artifacts = availableArtifacts(task);
  const traces = onlyStep
    ? task.logs.filter((log) => log.step === task.selected)
    : task.logs;
  const anyRunning = state.tasks.some((t) => t.status === "running");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "dark" ? "#1c1c1c" : "#ffffff");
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
  }, [task.logs.length, task.id, onlyStep, task.selected, logId]);

  function chooseTask(id: string) {
    dispatch({ type: "select-task", id });
    setFollow(false);
    setDetailsOpen(false);
    setLogId(null);
    setOnlyStep(false);
    setPreview(null);
  }
  function chooseStep(step: number) {
    setDetailsOpen(!(detailsOpen && task.selected === step));
    setFollow(false);
    setLogId(null);
    dispatch({ type: "select-step", step });
  }
  function chooseEvent(step: number, id: number) {
    setLogId(logId === id ? null : id);
    setFollow(false);
    setDetailsOpen(false);
    dispatch({ type: "select-step", step });
  }
  function resumeFollow() {
    setFollow(true);
    setDetailsOpen(false);
    setLogId(null);
    document.querySelector<HTMLButtonElement>("[data-run-primary]")?.focus();
  }
  function primaryAction() {
    if (task.status === "review") {
      setPreview(task.artifacts[2]);
      return;
    }
    const actions: Record<
      Exclude<RunStatus, "review">,
      "start" | "pause" | "resume" | "retry" | "reset"
    > = {
      ready: "start",
      running: "pause",
      paused: "resume",
      failed: "retry",
      complete: "reset",
    };
    dispatch({ type: actions[task.status] });
    if (task.status === "complete") dispatch({ type: "start" });
    setFollow(true);
    setDetailsOpen(false);
    setLogId(null);
  }
  function submitAnalysis() {
    dispatch({ type: "submit" });
    setPreview(null);
    setFollow(true);
    setDetailsOpen(false);
    setLogId(null);
  }
  function closeDetails() {
    setDetailsOpen(false);
    document
      .querySelector<HTMLButtonElement>(`[data-step="${task.selected}"]`)
      ?.focus();
  }
  const primaryLabel: Record<RunStatus, string> = {
    ready: "运行示例",
    running: "暂停",
    paused: "继续",
    review: "审阅分析",
    failed: "重试采集",
    complete: "重新运行",
  };
  const reviewing = preview?.step === 2 && task.status === "review";

  return (
    <div className="settings-preview style-unified monitor-demo">
      <div className="configuration-app">
        <aside className="workbench-sidebar" aria-label="示例任务">
          <header className="workbench-header">
            <div className="workbench-brand">
              <span className="brand-mark" aria-hidden="true" />
              <strong>LoreLab</strong>
            </div>
            <Button
              variant="ghost"
              className="theme-toggle"
              aria-label={`切换为${theme === "dark" ? "浅" : "深"}色主题`}
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </Button>
          </header>
          <nav
            className="category-navigation run-navigation"
            aria-label="选择任务"
          >
            {state.tasks.map((t) => (
              <Button
                key={t.id}
                variant="ghost"
                className={`category-button ${t.id === task.id ? "current-category" : ""}`}
                aria-current={t.id === task.id ? "page" : undefined}
                aria-label={`${t.title}，${statusLabels[t.status]}`}
                onClick={() => chooseTask(t.id)}
                title={statusLabels[t.status]}
              >
                <StatusMark status={t.status} />
                <span>{t.title}</span>
              </Button>
            ))}
          </nav>
        </aside>
        <div className="app-content">
          <main className="settings-scroll">
            <div className="content-width">
              <header className="page-heading">
                <h1>运行观测</h1>
                <span className="run-demo-label">Demo · 模拟数据</span>
              </header>
              <div className="configuration-groups run-groups">
                <section
                  className="form-group"
                  aria-labelledby="current-task-heading"
                >
                  <div className="section-heading">
                    <h2 id="current-task-heading">当前任务</h2>
                  </div>
                  <div className="group-content run-summary">
                    <div>
                      <h3>{task.title}</h3>
                      <span className={`run-status is-${task.status}`}>
                        <StatusMark status={task.status} />
                        {task.status === "failed"
                          ? "正文获取超时"
                          : statusLabels[task.status]}
                      </span>
                    </div>
                    <div className="button-group run-actions">
                      {!follow &&
                        ["running", "paused", "review"].includes(
                          task.status,
                        ) && (
                          <Button variant="ghost" onClick={resumeFollow}>
                            <Activity size={16} />
                            跟随运行
                          </Button>
                        )}
                      <Button
                        variant={
                          task.status === "running" ? "outline" : "primary"
                        }
                        onClick={primaryAction}
                        data-run-primary=""
                        data-od-focus-fallback=""
                      >
                        {task.status === "running" ? (
                          <Pause size={16} />
                        ) : task.status === "failed" ||
                          task.status === "complete" ? (
                          <RotateCcw size={16} />
                        ) : task.status === "review" ? (
                          <FileText size={16} />
                        ) : (
                          <Play size={16} />
                        )}
                        {primaryLabel[task.status]}
                      </Button>
                    </div>
                  </div>
                </section>
                <section
                  className="form-group"
                  aria-labelledby="run-flow-heading"
                >
                  <div className="section-heading">
                    <h2 id="run-flow-heading">运行流程</h2>
                  </div>
                  <div className="group-content">
                    <Pipeline
                      task={task}
                      expanded={detailsOpen}
                      choose={chooseStep}
                      motion={motion}
                    />
                    {detailsOpen && (
                      <section
                        id="run-step-details"
                        className="inline-editor run-details"
                        aria-label={`${selected.name}详情`}
                      >
                        <header>
                          <h3>{selected.name}</h3>
                          <span
                            className={`run-status is-${stepStatus(task, task.selected)}`}
                          >
                            <StatusMark
                              status={stepStatus(task, task.selected)}
                            />
                            {stepLabels[stepStatus(task, task.selected)]}
                          </span>
                          <Button
                            variant="ghost"
                            className="icon-button"
                            onClick={closeDetails}
                            aria-label="收起节点详情"
                          >
                            <X size={16} />
                          </Button>
                        </header>
                        <dl>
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
                        {task.selected < task.completed && (
                          <Button
                            variant="ghost"
                            onClick={() =>
                              setPreview(task.artifacts[task.selected])
                            }
                          >
                            <FileText size={16} />
                            预览 {selected.output}
                          </Button>
                        )}
                      </section>
                    )}
                  </div>
                </section>
                <section
                  className="form-group"
                  aria-labelledby="run-logs-heading"
                >
                  <div className="section-heading">
                    <h2 id="run-logs-heading">执行记录</h2>
                  </div>
                  <div className="group-content">
                    <label className="run-log-controls">
                      <span>仅看所选步骤</span>
                      <SwitchField
                        checked={onlyStep}
                        onChange={setOnlyStep}
                        label="仅看所选步骤"
                      />
                    </label>
                    <div className="run-logs" ref={traceRef}>
                      {traces.length ? (
                        <ul>
                          {traces.map((log) => (
                            <li
                              key={log.id}
                              className={`${log.step === task.selected ? "related-event" : ""} ${log.id === logId ? "selected-event" : ""}`}
                            >
                              <button
                                className="run-event"
                                aria-label={`查看事件：${log.message}`}
                                aria-expanded={log.id === logId}
                                aria-controls={
                                  log.id === logId
                                    ? `event-${log.id}`
                                    : undefined
                                }
                                onClick={() => chooseEvent(log.step, log.id)}
                              >
                                <span className="run-time">
                                  {traceTime(log.id)}
                                </span>
                                <StatusMark
                                  status={
                                    log.level === "error"
                                      ? "failed"
                                      : log.level === "warning"
                                        ? "review"
                                        : log.level === "success"
                                          ? "complete"
                                          : "waiting"
                                  }
                                  size={16}
                                />
                                <span>{log.message}</span>
                                <ChevronDown size={16} />
                              </button>
                              {log.id === logId && (
                                <p
                                  id={`event-${log.id}`}
                                  className="run-event-detail"
                                >
                                  {log.detail}
                                </p>
                              )}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="run-empty">此步骤尚无记录</p>
                      )}
                    </div>
                  </div>
                </section>
                {artifacts.length > 0 && (
                  <section
                    className="form-group"
                    aria-labelledby="run-artifacts-heading"
                  >
                    <div className="section-heading">
                      <h2 id="run-artifacts-heading">产物</h2>
                    </div>
                    <div className="group-content run-artifacts">
                      {artifacts.map((artifact) => (
                        <Button
                          key={artifact.name}
                          variant="ghost"
                          onClick={() => setPreview(artifact)}
                          aria-label={`预览 ${artifact.name}`}
                        >
                          <FileText size={16} />
                          {artifact.kind}
                        </Button>
                      ))}
                    </div>
                  </section>
                )}
              </div>
            </div>
          </main>
        </div>
      </div>
      <span className="sr-only" role="status">
        {task.title}：{statusLabels[task.status]}，当前步骤
        {steps[task.active].name}
      </span>
      <Modal
        open={!!preview}
        close={() => setPreview(null)}
        title={preview?.name ?? "产物预览"}
        description={reviewing ? "预先编写的示例分析" : undefined}
        wide
      >
        <pre className="run-file-preview">{preview?.content}</pre>
        {reviewing && (
          <div className="dialog-actions">
            <Button variant="primary" onClick={submitAnalysis}>
              提交并继续
            </Button>
          </div>
        )}
      </Modal>
    </div>
  );
}
