/**
 * [INPUT]: 固定功能分类、当前页面与主题、受草稿保护的导航回调。
 * [OUTPUT]: 可折叠全局侧栏；窄屏改用页面选择器。
 * [POS]: SettingsApp 的唯一导航外壳；任务选择留在页面内部。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { useState } from "react";
import {
  Activity,
  FolderOpen,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  SlidersHorizontal,
  Sun,
} from "lucide-react";
import { Button, SelectField } from "../components/ui";
import { categories, type Category } from "./model";

const icons = {
  services: Plug,
  capture: SlidersHorizontal,
  storage: FolderOpen,
  diagnostics: Activity,
};
export function WorkspaceSidebar({
  category,
  navigate,
  theme,
  toggleTheme,
}: {
  category: Category;
  navigate: (category: Category) => void;
  theme: "light" | "dark";
  toggleTheme: () => void;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const themeLabel = theme === "dark" ? "切换为浅色主题" : "切换为深色主题";
  return (
    <aside
      className="workbench-sidebar"
      aria-label="LoreLab 工作区"
      data-collapsed={collapsed}
    >
      <header className="workbench-header">
        <div className="workbench-brand" aria-label="LoreLab">
          <span className="brand-mark" aria-hidden="true" />
          <strong>LoreLab</strong>
        </div>
        <Button
          variant="ghost"
          className="sidebar-collapse icon-button"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? "展开侧栏" : "收起侧栏"}
          title={collapsed ? "展开侧栏" : "收起侧栏"}
          aria-expanded={!collapsed}
          aria-controls="workspace-navigation"
        >
          {collapsed ? (
            <PanelLeftOpen size={18} />
          ) : (
            <PanelLeftClose size={18} />
          )}
        </Button>
      </header>
      <nav
        id="workspace-navigation"
        className="category-navigation"
        aria-label="主导航"
      >
        {categories.map((item) => {
          const Icon = icons[item.id];
          return (
            <Button
              key={item.id}
              variant="ghost"
              className={
                "category-button " +
                (category === item.id ? "current-category" : "")
              }
              aria-label={item.label}
              title={collapsed ? item.label : undefined}
              aria-current={category === item.id ? "page" : undefined}
              onClick={() => navigate(item.id)}
              data-od-focus-fallback={category === item.id ? "" : undefined}
            >
              <Icon size={18} />
              <span>{item.label}</span>
            </Button>
          );
        })}
      </nav>
      <div className="mobile-navigation">
        <SelectField
          label="页面"
          value={categories.find((item) => item.id === category)!.label}
          options={categories.map((item) => item.label)}
          onChange={(label) =>
            navigate(categories.find((item) => item.label === label)!.id)
          }
        />
      </div>
      <footer className="sidebar-foot">
        <Button
          variant="ghost"
          className="sidebar-theme"
          onClick={toggleTheme}
          aria-label={themeLabel}
          title={themeLabel}
        >
          {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          <span>{theme === "dark" ? "浅色外观" : "深色外观"}</span>
        </Button>
      </footer>
    </aside>
  );
}
