/**
 * [INPUT]: 公开产品职责和合成任务、原文、分析提交。
 * [OUTPUT]: 示例任务与纯 reducer；状态、产物和日志共用一个状态源。
 * [POS]: 独立工作台的内存模拟，不访问服务、文件或模型。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
export type RunStatus =
  "ready" | "running" | "paused" | "review" | "failed" | "complete";
export type StepStatus =
  "waiting" | "running" | "paused" | "review" | "failed" | "complete" | "ready";
export type Level = "info" | "warning" | "error" | "success";
export interface Trace {
  id: number;
  step: number;
  level: Level;
  message: string;
  detail: string;
}
export interface Artifact {
  name: string;
  step: number;
  kind: string;
  summary: string;
  content: string;
}
export interface Task {
  id: string;
  title: string;
  subtitle: string;
  source: string;
  sourceCount: number;
  status: RunStatus;
  active: number;
  completed: number;
  selected: number;
  approved: boolean;
  logs: Trace[];
  artifacts: Artifact[];
}
export interface State {
  tasks: Task[];
  taskId: string;
}
export const steps = [
  {
    id: "source",
    name: "选择来源",
    owner: "Cubox",
    detail: "保留来源与引用",
    icon: "source",
    output: "sources.json",
    description: "读取选定来源，保留标题、链接与引用关系。",
    input: "已选择的收藏",
    result: "来源清单",
  },
  {
    id: "capture",
    name: "采集原文",
    owner: "Soota",
    detail: "获取完整上下文",
    icon: "capture",
    output: "context.md",
    description: "采集完整原文，保留上下文。",
    input: "来源清单",
    result: "原文上下文",
  },
  {
    id: "analysis",
    name: "分析与审阅",
    owner: "Agent",
    detail: "提交分析结果",
    icon: "analysis",
    output: "analysis.json",
    description: "阅读原文，核对观点与来源，再提交分析。",
    input: "原文上下文",
    result: "已审阅的分析提交",
  },
  {
    id: "render",
    name: "整理笔记",
    owner: "LoreLab",
    detail: "校验并渲染内容",
    icon: "render",
    output: "note.md",
    description: "将已审阅的内容整理为笔记，保留来源依据。",
    input: "分析提交",
    result: "带来源的 Markdown 笔记",
  },
  {
    id: "delivery",
    name: "交付产物",
    owner: "Obsidian",
    detail: "核对目标与产物",
    icon: "delivery",
    output: "delivery.json",
    description: "核对笔记、来源与目标位置，确认这次交付。",
    input: "渲染后的笔记",
    result: "交付记录",
  },
] as const;
export const statusLabels: Record<RunStatus, string> = {
  ready: "等待运行",
  running: "运行中",
  paused: "已暂停",
  review: "等待审阅",
  failed: "需要处理",
  complete: "已完成",
};
export const stepLabels: Record<StepStatus, string> = {
  waiting: "等待",
  running: "处理中",
  paused: "已暂停",
  review: "等待提交",
  failed: "采集超时",
  complete: "已完成",
  ready: "就绪",
};
const sourceContent = JSON.stringify(
  {
    demo: true,
    sources: [
      { title: "为笔记保留来源", url: "https://example.com/notes-and-sources" },
      {
        title: "从原文到可复用的知识",
        url: "https://example.com/reusable-knowledge",
      },
      {
        title: "建立轻量的审阅流程",
        url: "https://example.com/review-workflow",
      },
    ],
    note: "预先编写的示例，不对应已获取的真实网页。",
  },
  null,
  2,
);
function artifactsFor(title: string): Artifact[] {
  return [
    {
      name: "sources.json",
      step: 0,
      kind: "来源",
      summary: "来源链接与引用关系",
      content: sourceContent,
    },
    {
      name: "context.md",
      step: 1,
      kind: "原文",
      summary: "3 份来源，按原文整理",
      content:
        "# 原文上下文 · 示例\n\n## 为笔记保留来源\n\n理解一份材料时，应保留它回答的问题、适用条件与来源。脱离这些条件的摘要，可能会改变原文含义。\n\n## 从原文到可复用的知识\n\n把来源快照与自己的理解分开保存，有助于后续核对。来源可以支持多个主题，笔记也可以综合多个来源。\n\n## 建立轻量的审阅流程\n\n先完整阅读，再检查引用与推断，最后核对交付内容。\n\n---\n以上均为演示文案，并非网络采集结果。",
    },
    {
      name: "analysis.json",
      step: 2,
      kind: "分析",
      summary: "示例分析与来源映射",
      content: JSON.stringify(
        {
          demo: true,
          title,
          thesis: "来源、理解和交付应当能够相互追溯。",
          points: ["保留来源与上下文", "区分原文和推断", "交付前回读核对"],
          reviewed: true,
        },
        null,
        2,
      ),
    },
    {
      name: "note.md",
      step: 3,
      kind: "笔记",
      summary: "完整笔记与来源依据",
      content: `# ${title}\n\n一篇能够长期使用的笔记，应当让后来的读者知道：它在回答什么问题，结论来自哪里，哪些部分是作者自己的理解。\n\n## 保留来源的上下文\n\n采集阶段保留原文与链接，分析阶段再建立观点和证据之间的关系。这样，即使观点后来发生变化，也能够回到来源重新判断。\n\n## 让审阅成为一个明确步骤\n\n内容整理完成后，检查适用条件、引用和推断是否清楚，再把核对过的版本交付到知识库。已有人工修改需要另行审阅。\n\n## 来源\n\n- [为笔记保留来源](https://example.com/notes-and-sources)\n- [从原文到可复用的知识](https://example.com/reusable-knowledge)\n- [建立轻量的审阅流程](https://example.com/review-workflow)\n\n> 独立工作台示例；以上内容预先编写，未访问真实来源或知识库。`,
    },
    {
      name: "delivery.json",
      step: 4,
      kind: "交付",
      summary: "示例目标与内容核对",
      content: JSON.stringify(
        {
          demo: true,
          target: `示例知识库/资料整理/${title}.md`,
          mode: "new-path",
          writtenToVault: false,
          contentChecked: true,
        },
        null,
        2,
      ),
    },
  ];
}
export function initialState(): State {
  const create = (
    id: string,
    title: string,
    subtitle: string,
    status: RunStatus,
    active: number,
    completed: number,
  ): Task => ({
    id,
    title,
    subtitle,
    source: "Cubox 收藏",
    sourceCount: 3,
    status,
    active,
    completed,
    selected: active,
    approved: status === "complete",
    artifacts: artifactsFor(title),
    logs: [],
  });
  const ready = create(
    "DEMO-104",
    "从收藏到知识笔记",
    "3 篇文章 · 笔记整理",
    "ready",
    0,
    0,
  );
  ready.logs = [
    {
      id: 1,
      step: 0,
      level: "info",
      message: "示例任务已就绪",
      detail: "已选择 3 份演示来源，等待运行。",
    },
  ];
  const failed = create(
    "DEMO-103",
    "一份待恢复的采集",
    "网页原文 · 需要处理",
    "failed",
    1,
    1,
  );
  failed.logs = [
    {
      id: 1,
      step: 0,
      level: "success",
      message: "来源清单已保留",
      detail: "示例来源已记录，可以从失败步骤继续。",
    },
    {
      id: 2,
      step: 1,
      level: "info",
      message: "开始获取网页原文",
      detail: "Soota · 示例网页采集。",
    },
    {
      id: 3,
      step: 1,
      level: "error",
      message: "正文获取超时",
      detail: "示例服务未在预期时间内返回正文。重试会保留已完成的来源步骤。",
    },
  ];
  const done = create(
    "DEMO-102",
    "让知识保留来处",
    "3 篇文章 · 5 份产物",
    "complete",
    4,
    5,
  );
  done.logs = steps.map((s, i) => ({
    id: i + 1,
    step: i,
    level: "success",
    message: `${s.name}已完成`,
    detail: `已生成示例产物 ${s.output}。`,
  }));
  return { tasks: [ready, failed, done], taskId: ready.id };
}
export type Action =
  | { type: "select-task"; id: string }
  | { type: "select-step"; step: number }
  | {
      type:
        | "start"
        | "pause"
        | "resume"
        | "retry"
        | "submit"
        | "reset"
        | "tick"
        | "hide";
    };
function log(
  task: Task,
  step: number,
  level: Level,
  message: string,
  detail: string,
): Task {
  return {
    ...task,
    logs: [
      ...task.logs,
      { id: (task.logs.at(-1)?.id ?? 0) + 1, step, level, message, detail },
    ],
  };
}
function tick(task: Task): Task {
  if (task.status !== "running") return task;
  const i = task.active;
  let next = log(
    { ...task, completed: i + 1 },
    i,
    "success",
    `${steps[i].name}已完成`,
    `示例产物 ${steps[i].output} 已可预览。`,
  );
  if (i === 4) return { ...next, status: "complete" };
  next = { ...next, active: i + 1 };
  if (i + 1 === 2 && !next.approved)
    return log(
      { ...next, status: "review" },
      2,
      "warning",
      "等待 Agent 分析提交",
      "原文已就绪。查看示例分析后，点击“提交示例分析”继续。",
    );
  return log(
    next,
    i + 1,
    "info",
    `开始${steps[i + 1].name}`,
    steps[i + 1].detail,
  );
}
export function reducer(state: State, action: Action): State {
  if (action.type === "select-task")
    return state.tasks.some((t) => t.id === action.id)
      ? { ...state, taskId: action.id }
      : state;
  if (action.type === "tick") return { ...state, tasks: state.tasks.map(tick) };
  if (action.type === "hide")
    return {
      ...state,
      tasks: state.tasks.map((t) =>
        t.status === "running"
          ? log(
              { ...t, status: "paused" },
              t.active,
              "info",
              "演示已暂停",
              "页面进入后台，回来后可继续。",
            )
          : t,
      ),
    };
  return {
    ...state,
    tasks: state.tasks.map((task) => {
      if (task.id !== state.taskId) return task;
      if (action.type === "select-step")
        return action.step >= 0 && action.step < steps.length
          ? { ...task, selected: action.step }
          : task;
      if (action.type === "reset")
        return {
          ...task,
          status: "ready",
          active: 0,
          completed: 0,
          selected: 0,
          approved: false,
          logs: [
            {
              id: 1,
              step: 0,
              level: "info",
              message: "示例任务已重置",
              detail: "只重置当前任务，其他任务的状态保留。",
            },
          ],
        };
      if (action.type === "start" && task.status === "ready")
        return log(
          { ...task, status: "running", selected: task.active },
          task.active,
          "info",
          `开始${steps[task.active].name}`,
          "正在模拟此步骤；没有外部服务调用。",
        );
      if (action.type === "pause" && task.status === "running")
        return log(
          { ...task, status: "paused" },
          task.active,
          "info",
          "演示已暂停",
          "当前进度与已完成产物保留。",
        );
      if (action.type === "resume" && task.status === "paused")
        return log(
          { ...task, status: "running" },
          task.active,
          "info",
          "继续演示",
          "从暂停的步骤继续。",
        );
      if (action.type === "retry" && task.status === "failed")
        return log(
          { ...task, status: "running", selected: task.active },
          task.active,
          "info",
          "重试当前采集",
          "示例连接恢复，已完成的步骤不重复执行。",
        );
      if (action.type === "submit" && task.status === "review")
        return log(
          { ...task, status: "running", approved: true, selected: 2 },
          2,
          "info",
          "已提交示例分析",
          "提交预先编写的演示内容；未调用语言模型。",
        );
      return task;
    }),
  };
}
export function stepStatus(task: Task, index: number): StepStatus {
  if (index < task.completed) return "complete";
  if (index !== task.active) return "waiting";
  return task.status;
}
export function availableArtifacts(task: Task) {
  return task.artifacts.filter((a) => a.step < task.completed);
}
export function traceTime(id: number) {
  return `00:${String(Math.floor((id - 1) * 1.5)).padStart(2, "0")}`;
}
