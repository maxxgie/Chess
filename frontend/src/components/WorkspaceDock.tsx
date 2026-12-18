import type { ReactNode } from "react";

export interface DockTab {
  id: string;
  label: string;
  icon: string;
  title: string;
  kicker: string;
  content: ReactNode;
}

interface WorkspaceDockProps {
  tabs: DockTab[];
  activeTab: string | null;
  onSelect: (id: string | null) => void;
}

export function WorkspaceDock({ tabs, activeTab, onSelect }: WorkspaceDockProps) {
  const active = tabs.find((tab) => tab.id === activeTab) ?? null;

  return (
    <>
      {active && (
        <aside className="workspace-dock" aria-label={`${active.title} workspace`}>
          <div className="dock-body">
            <div className="dock-header">
              <div>
                <div className="dock-title">{active.title}</div>
                <div className="dock-kicker">{active.kicker}</div>
              </div>
              <button
                type="button"
                className="icon-button dock-close"
                onClick={() => onSelect(null)}
                aria-label={`Close ${active.title}`}
                title="Close workspace (Esc)"
              >
                ×
              </button>
            </div>
            {active.content}
          </div>
        </aside>
      )}

      <nav className="dock-rail" aria-label="Workspace tools">
        {tabs.map((tab) => (
          <button
            type="button"
            key={tab.id}
            className={`icon-button ${activeTab === tab.id ? "active" : ""}`}
            onClick={() => onSelect(activeTab === tab.id ? null : tab.id)}
            title={tab.label}
            aria-label={`Open ${tab.label}`}
            aria-pressed={activeTab === tab.id}
          >
            {tab.icon}
          </button>
        ))}
      </nav>
    </>
  );
}

export type { WorkspaceDockProps };
