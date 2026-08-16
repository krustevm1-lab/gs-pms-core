import { useEffect, useState } from "react";

type Theme = "light" | "dark";

function systemTheme(): Theme {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function storedOverride(): Theme | null {
  const stored = localStorage.getItem("theme");
  return stored === "light" || stored === "dark" ? stored : null;
}

export function useTheme() {
  const [override, setOverride] = useState<Theme | null>(storedOverride);
  const [system, setSystem] = useState<Theme>(systemTheme);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => setSystem(systemTheme());
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, []);

  useEffect(() => {
    if (override) {
      document.documentElement.setAttribute("data-theme", override);
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
  }, [override]);

  const effective = override ?? system;

  function toggle() {
    const next: Theme = effective === "dark" ? "light" : "dark";
    setOverride(next);
    localStorage.setItem("theme", next);
  }

  return { theme: effective, toggle };
}
