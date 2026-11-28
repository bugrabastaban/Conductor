import { BarChart3, BrainCircuit, Cable, ClipboardList, ListTree, Moon, ShieldCheck, Sun, Workflow } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useMatch, useParams } from "react-router-dom";
import { actionable, approvalList } from "./api/queries";
import { useEvents } from "./api/use-events";
import { Tasks } from "./Tasks";
import { Button, Skeleton, StatePanel } from "./ui";

const RunView = lazy(() => import("./run/RunView").then(module => ({ default: module.RunView })));
const Approvals = lazy(() => import("./approvals/Approvals"));
const TraceExplorer = lazy(() => import("./trace/TraceExplorer"));
const Analytics = lazy(() => import("./analytics/Analytics"));
const Memories = lazy(() => import("./memory/Memories"));
type Theme = "dark" | "light";
const destinations = [
  { href: "/tasks", label: "Tasks", icon: ClipboardList },
  { href: "/approvals", label: "Approvals", icon: ShieldCheck },
  { href: "/trace", label: "Trace", icon: ListTree },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/memory", label: "Memory", icon: BrainCircuit },
];

function ConnectionIndicator({ connection, reconnect }: ReturnType<typeof useEvents>) {
  const label = {
    connecting: "Connecting", connected: "Connected", reconnecting: "Reconnecting",
    disconnected: "Disconnected", finished: "Stream ended",
  }[connection];
  return <div className="connection-group">
    <span className={"connection " + connection} role="status"
      aria-label={connection === "finished" ? "Task event stream ended" : "Event stream " + label.toLowerCase()}>
      <span className="connection-dot" />{label}
    </span>
    {connection === "disconnected" && <Button variant="ghost" className="icon-button" onClick={reconnect}
      title="Reconnect to event stream" aria-label="Reconnect to event stream"><Cable size={17} /></Button>}
  </div>;
}

function TaskConnection({ taskId }: { taskId: string }) {
  return <ConnectionIndicator {...useEvents(taskId)} />;
}

function RunRoute() {
  const { taskId } = useParams();
  if (!taskId) return <Navigate to="/tasks" replace />;
  return <Suspense fallback={<div className="view"><Skeleton label="Loading run" /></div>}>
    <RunView key={taskId} taskId={taskId} />
  </Suspense>;
}

export function App() {
  const run = useMatch("/tasks/:taskId");
  const trace = useMatch("/trace/:taskId");
  const taskId = run?.params.taskId ?? trace?.params.taskId;
  const { pathname } = useLocation();
  const page = destinations.find(item => pathname === item.href || pathname.startsWith(item.href + "/"));
  const globalEvents = useEvents();
  const pendingApprovals = useQuery(approvalList("pending"));
  const pendingCount = pendingApprovals.data?.filter(actionable).length ?? 0;
  const [theme, setTheme] = useState<Theme>(() => {
    try { return localStorage.getItem("conductor-theme") === "light" ? "light" : "dark"; }
    catch { return "dark"; }
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("conductor-theme", theme); } catch { /* Storage can be disabled. */ }
  }, [theme]);

  return <div className="shell">
    <a href="#content" className="skip-link">Skip to content</a>
    <aside className="sidebar" aria-label="Workspace">
      <Link className="brand" to="/tasks" aria-label="Conductor home">
        <span className="brand-icon"><Workflow size={21} aria-hidden="true" /></span>
        <span>Conductor</span>
      </Link>
      <nav aria-label="Main navigation">
        <div className="nav-heading">Workspace</div>
        {destinations.map(({ href, label, icon: Icon }) => <NavLink key={href} to={href}
          className={({ isActive }) => "nav-item" + (isActive ? " nav-active" : "")}>
          <Icon size={18} aria-hidden="true" />{label}
          {href === "/approvals" && pendingCount > 0 && <span className="nav-count" aria-label={pendingCount + " pending approvals"}>
            {pendingCount}
          </span>}
        </NavLink>)}
      </nav>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-path">
          <Link to="/tasks">Workspace</Link><span aria-hidden="true">/</span><span>{run ? "Run view" : page?.label ?? "Tasks"}</span>
        </div>
        <div className="topbar-actions">
          {taskId ? <TaskConnection key={taskId} taskId={taskId} /> : <ConnectionIndicator {...globalEvents} />}
          <Button variant="ghost" className="icon-button theme-toggle"
            aria-label={"Switch to " + (theme === "dark" ? "light" : "dark") + " theme"}
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </Button>
        </div>
      </header>
      <main id="content" tabIndex={-1}>
        <Suspense fallback={<div className="view"><Skeleton label="Loading view" /></div>}>
          <Routes>
            <Route path="/" element={<Navigate to="/tasks" replace />} />
            <Route path="/tasks" element={<Tasks />} />
            <Route path="/tasks/:taskId" element={<RunRoute />} />
            <Route path="/approvals/:approvalId?" element={<Approvals />} />
            <Route path="/trace/:taskId?" element={<TraceExplorer />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/memory" element={<Memories />} />
            <Route path="*" element={<StatePanel error title="Page not found" message="This address is outside the workspace."
              action={<Link to="/tasks" className="button button-secondary">Back to tasks</Link>} />} />
          </Routes>
        </Suspense>
      </main>
    </div>
  </div>;
}
