import { useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";

export function useMeasure<T extends HTMLElement>(): { ref: MutableRefObject<T | null>; size: { width: number; height: number } } {
  const ref = useRef<T | null>(null) as MutableRefObject<T | null>;
  const [size, setSize] = useState({ width: 0, height: 0 });

  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () => {
      const rect = element.getBoundingClientRect();
      setSize({ width: rect.width, height: rect.height });
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    window.addEventListener("resize", update);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", update);
    };
  }, []);

  return { ref, size };
}
