import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import Icon from "./Icon";
import Logo, { LogoMark } from "./Logo";
import { ThemeToggle } from "./Theme";
import { useLibrary } from "../lib/library";
import { displayName } from "../lib/format";

const COLLAPSE_KEY = "studygen:sidebar-collapsed";

/** Layout for the app pages: sidebar with navigation and the document library. */
export default function AppShell() {
  const location = useLocation();
  // The drawer remembers the page it was opened on, so navigating closes it.
  const [drawerAt, setDrawerAt] = useState(null);
  const drawerOpen = drawerAt === location.pathname;
  const setDrawerOpen = (open) => setDrawerAt(open ? location.pathname : null);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === "1");

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e) => e.key === "Escape" && setDrawerAt(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  function toggleCollapsed() {
    setCollapsed((c) => {
      localStorage.setItem(COLLAPSE_KEY, c ? "0" : "1");
      return !c;
    });
  }

  return (
    <div className="flex h-[100dvh] overflow-hidden bg-bg">
      {/* Desktop sidebar */}
      <aside
        className={`hidden shrink-0 border-r border-line bg-sunken/60 transition-[width] duration-200 ease-out lg:block ${
          collapsed ? "w-[68px]" : "w-64"
        }`}
      >
        <Sidebar collapsed={collapsed} onToggle={toggleCollapsed} />
      </aside>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button
            type="button"
            className="absolute inset-0 animate-fade-in bg-ink/30 backdrop-blur-[2px]"
            aria-label="Close navigation"
            onClick={() => setDrawerOpen(false)}
          />
          <aside className="relative h-full w-72 max-w-[85vw] animate-slide-in-left border-r border-line bg-bg shadow-lift">
            <Sidebar onClose={() => setDrawerOpen(false)} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile top bar */}
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-line bg-bg/80 px-3 backdrop-blur lg:hidden">
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open navigation"
          >
            <Icon name="menu" />
          </button>
          <Logo to="/dashboard" />
          <ThemeToggle />
        </header>

        <main className="min-h-0 flex-1 overflow-y-auto">
          <div key={location.pathname} className="h-full animate-fade-up">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}

function Sidebar({ collapsed = false, onToggle, onClose }) {
  const docs = useLibrary();

  const navItem = ({ isActive }) =>
    `flex h-9 items-center gap-3 rounded-lg px-2.5 text-sm font-medium transition ${
      isActive ? "bg-surface text-ink shadow-soft" : "text-muted hover:bg-surface/70 hover:text-ink"
    } ${collapsed ? "justify-center" : ""}`;

  return (
    <div className="flex h-full flex-col">
      <div className={`flex h-16 items-center ${collapsed ? "justify-center" : "justify-between px-4"}`}>
        {collapsed ? (
          <Link to="/" aria-label="StudyGen home">
            <LogoMark />
          </Link>
        ) : (
          <Logo />
        )}
        {onClose && (
          <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close navigation">
            <Icon name="x" />
          </button>
        )}
      </div>

      <nav className="space-y-1 px-3" aria-label="Main">
        <NavLink to="/dashboard" className={navItem} title="Dashboard">
          <Icon name="grid" />
          {!collapsed && "Dashboard"}
        </NavLink>
        <NavLink to="/upload" className={navItem} title="Upload a PDF">
          <Icon name="upload" />
          {!collapsed && "Upload PDF"}
        </NavLink>
        <NavLink to="/progress" className={navItem} title="Progress">
          <Icon name="chart" />
          {!collapsed && "Progress"}
        </NavLink>
        <NavLink to="/revise" className={navItem} title="Revise saved flashcards">
          <Icon name="cards" />
          {!collapsed && "Revise cards"}
        </NavLink>
      </nav>

      <div className="mt-6 min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {!collapsed && (
          <p className="mb-2 px-2.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">Library</p>
        )}
        {docs.length === 0 && !collapsed && (
          <p className="px-2.5 text-[13px] leading-5 text-subtle">Your uploaded PDFs will appear here.</p>
        )}
        <ul className="space-y-0.5">
          {docs.map((d) => (
            <li key={d.id}>
              <NavLink
                to={`/study/${d.id}`}
                title={d.filename}
                className={({ isActive }) =>
                  `group flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13px] transition ${
                    isActive ? "bg-accent-soft text-accent" : "text-muted hover:bg-surface/70 hover:text-ink"
                  } ${collapsed ? "justify-center" : ""}`
                }
              >
                <Icon name="file" size={16} className={d.expired ? "opacity-40" : ""} />
                {!collapsed && (
                  <span className={`min-w-0 flex-1 truncate ${d.expired ? "line-through opacity-60" : ""}`}>
                    {displayName(d)}
                  </span>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
      </div>

      <div className={`border-t border-line p-3 ${collapsed ? "space-y-2" : ""}`}>
        {!collapsed && (
          <div className="mb-2 flex items-start gap-2 rounded-lg px-2.5 py-2 text-[12px] leading-4 text-subtle">
            <Icon name="shield" size={15} className="mt-px" />
            <span>AI by Google Gemini. Document text is sent to Google to answer.</span>
          </div>
        )}
        <div className={`flex items-center ${collapsed ? "flex-col gap-1" : "justify-between"}`}>
          <ThemeToggle />
          {onToggle && (
            <button
              type="button"
              className="btn btn-ghost btn-icon"
              onClick={onToggle}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              <Icon name={collapsed ? "chevronRight" : "chevronLeft"} />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
