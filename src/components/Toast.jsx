import { useCallback, useMemo, useRef, useState } from "react";
import Icon from "./Icon";

import { ToastContext } from "./toastContext";

const STYLES = {
  success: { icon: "check", tone: "text-success bg-success/10" },
  error: { icon: "alert", tone: "text-danger bg-danger/10" },
  info: { icon: "info", tone: "text-accent bg-accent-soft" },
};

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id) => setToasts((t) => t.filter((x) => x.id !== id)), []);

  const push = useCallback(
    (type, title, description) => {
      const id = nextId.current++;
      setToasts((t) => [...t.slice(-3), { id, type, title, description }]);
      setTimeout(() => dismiss(id), type === "error" ? 7000 : 4000);
    },
    [dismiss]
  );

  const api = useMemo(
    () => ({
      success: (title, description) => push("success", title, description),
      error: (title, description) => push("error", title, description),
      info: (title, description) => push("info", title, description),
    }),
    [push]
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 top-3 z-[100] flex flex-col items-center gap-2 px-4 sm:top-auto sm:bottom-6 sm:right-6 sm:left-auto sm:items-end"
      >
        {toasts.map((t) => {
          const s = STYLES[t.type];
          return (
            <div
              key={t.id}
              role={t.type === "error" ? "alert" : "status"}
              className="card pointer-events-auto flex w-full max-w-sm animate-toast-in items-start gap-3 p-3.5 shadow-lift"
            >
              <span className={`mt-0.5 grid h-7 w-7 place-items-center rounded-full ${s.tone}`}>
                <Icon name={s.icon} size={15} strokeWidth={2.2} />
              </span>
              <div className="min-w-0 flex-1 pt-0.5">
                <p className="text-sm font-medium">{t.title}</p>
                {t.description && <p className="mt-0.5 text-[13px] leading-5 text-muted">{t.description}</p>}
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                className="btn btn-ghost h-7 w-7 rounded-md p-0"
                aria-label="Dismiss"
              >
                <Icon name="x" size={14} />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}
