/**
 * [INPUT]: 内存任务 reducer 与观测视图的可见状态。
 * [OUTPUT]: 在应用会话中保留的模拟进度；离页或后台暂停。
 * [POS]: SettingsApp 持有，RunMonitor 读取；不调用真实脚本。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useEffect, useReducer } from "react";
import { initialState, reducer } from "./model";

export function useRuns(visible: boolean) {
  const [state, dispatch] = useReducer(reducer, undefined, initialState);
  const running = state.tasks.some((task) => task.status === "running");
  useEffect(() => {
    if (!visible) {
      dispatch({ type: "hide" });
      return;
    }
    if (!running) return;
    const timer = window.setInterval(() => dispatch({ type: "tick" }), 1600);
    return () => window.clearInterval(timer);
  }, [visible, running]);
  useEffect(() => {
    const pause = () => {
      if (document.hidden) dispatch({ type: "hide" });
    };
    document.addEventListener("visibilitychange", pause);
    return () => document.removeEventListener("visibilitychange", pause);
  }, []);
  return { state, dispatch };
}
export type RunStore = ReturnType<typeof useRuns>;
