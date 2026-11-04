/**
 * [INPUT]: 当前分类、草稿保护导航与共享主题。
 * [OUTPUT]: 桌面顶部功能导航；窄屏页面选择器。
 * [POS]: 全局功能入口，与运行视图内的任务目录分层。
 * [PROTOCOL]: 变更时更新此头部，然后检查 AGENTS.md
 */
import { Activity, FolderOpen, Moon, Plug, SlidersHorizontal, Sun } from 'lucide-react';
import { Button, SelectField } from '../components/ui';
import { categories, type Category } from './model';

const icons = { services: Plug, capture: SlidersHorizontal, storage: FolderOpen, diagnostics: Activity };
export function WorkspaceNavigation({ category, navigate, theme, toggleTheme }: {
  category: Category; navigate: (category: Category) => void;
  theme: 'light' | 'dark'; toggleTheme: () => void;
}) {
  const themeLabel = theme === 'dark' ? '切换为浅色主题' : '切换为深色主题';
  return <header className="workspace-bar">
    <div className="workbench-brand" aria-label="LoreLab">
      <span className="brand-mark" aria-hidden="true" /><strong>LoreLab</strong>
    </div>
    <nav className="workspace-navigation" aria-label="主导航">
      {categories.map(item => {
        const Icon = icons[item.id];
        return <Button key={item.id} variant="ghost" className="workspace-link"
          aria-label={item.label} aria-current={category === item.id ? 'page' : undefined}
          onClick={() => navigate(item.id)} data-od-focus-fallback={category === item.id ? '' : undefined}>
          <Icon size={17} aria-hidden="true" /><span>{item.label}</span>
        </Button>;
      })}
    </nav>
    <div className="workspace-mobile-navigation"><SelectField label="页面"
      value={categories.find(item => item.id === category)!.label} options={categories.map(item => item.label)}
      onChange={label => navigate(categories.find(item => item.label === label)!.id)} /></div>
    <Button variant="ghost" className="workspace-theme icon-button" onClick={toggleTheme} aria-label={themeLabel} title={themeLabel}>
      {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
    </Button>
  </header>;
}
