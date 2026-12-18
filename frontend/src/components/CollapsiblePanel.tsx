import { useState, useCallback, useRef, useEffect } from "react";
import type { ReactNode } from "react";

interface CollapsiblePanelProps {
  title: string;
  defaultOpen?: boolean;
  children: ReactNode;
}

export function CollapsiblePanel({ title, defaultOpen = true, children }: CollapsiblePanelProps) {
  const [isOpen, setIsOpen] = useState(defaultOpen);
  const contentRef = useRef<HTMLDivElement>(null);
  const heightRef = useRef(0);

  useEffect(() => {
    if (contentRef.current) {
      heightRef.current = contentRef.current.scrollHeight;
    }
  }, [isOpen, children]);

  const toggle = useCallback(() => setIsOpen((prev) => !prev), []);

  return (
    <div className="panel collapsible">
      <div
        className="panel-header"
        onClick={toggle}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") toggle();
        }}
      >
        <span className="panel-title">{title}</span>
        <span className="panel-chevron">{isOpen ? "▲" : "▼"}</span>
      </div>
      <div
        ref={contentRef}
        className={`panel-content ${isOpen ? "open" : "closed"}`}
        style={{ maxHeight: isOpen ? heightRef.current : 0 }}
      >
        {children}
      </div>
    </div>
  );
}

export type { CollapsiblePanelProps };
