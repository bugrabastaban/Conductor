import { BarChart3, BrainCircuit, Cable, ClipboardList, ListTree, Moon, ShieldCheck, Sun, Workflow } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useMatch, useParams } from "react-router-dom";
import { useEvents } from "./api/use-events";
import { Tasks } from "./Tasks";
import { Button, Skeleton, StatePanel } from "./ui";

const RunView = lazy(() => import("./run/RunView").then(module => ({ default: module.RunView })));
type Theme = "dark" | "light";
const reserved = [
  { label: "Approvals", icon: ShieldCheck },
  { label: "Trace", icon: ListTree },
  { label: "Analytics", icon: BarChart3 },
  { label: "Memory", icon: BrainCircuit },
];

function ConnectionIndicator({ taskId }: { taskId?: string }) {
  const { connection, reconnect } = useEvents(taskId);
  const label = { connecting: "Connecting", connected: "Connected", reconnecting: "Reconnecting", disconnected: "Disconnected" }[connection];
  return <div className="connection-group">
    <span className={"connection " + connection} role="status" aria-label={"Event stream " + label.toLowerCase()}>
      <span className="connection-dot" />{label}
    </span>
    {connection === "disconnected" && <Button variant="ghost" className="icon-button" onClick={reconnect}
      title="Reconnect to event stream" aria-label="Reconnect to event stream"><Cable size={17} /></Button>}
  </div>;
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
  const onTasks = useMatch("/tasks");
  const [theme, setTheme] = useState<Theme>(() => {
    try { return localStorage.getItem("conductor-theme") === "light" ? "light" : "dark"; }
    catch { return "dark"; }
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("conductor-theme", theme); } catch { /* Storage can be disabled. */ }
  }, [theme]);

  const isTaskPage = !!(onTasks || run);
  return <div className="shell">
    <a href="#content" className="skip-link">Skip to content</a>
    <aside className="sidebar" aria-label="Workspace">
      <Link className="brand" to="/tasks" aria-label="Conductor home">
        <span className="brand-icon"><Workflow size={21} aria-hidden="true" /></span>
        <span>Conductor</span>
      </Link>
      <nav aria-label="Main navigation">
        <div className="nav-heading">Workspace</div>
        <Link className={isTaskPage ? "nav-item nav-active" : "nav-item"} to="/tasks"
          aria-current={isTaskPage ? "page" : undefined}><ClipboardList size={18} aria-hidden="true" />Tasks</Link>
        {reserved.map(({ label, icon: Icon }) => <span key={label} className="nav-item nav-reserved"
          title={label + " is reserved for T10"}>
          <Icon size={18} aria-hidden="true" />{label}<span className="nav-version">T10</span>
        </span>)}
      </nav>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-path">
          <Link to="/tasks">Workspace</Link><span aria-hidden="true">/</span><span>{run ? "Run view" : "Tasks"}</span>
        </div>
        <div className="topbar-actions">
          {isTaskPage && <ConnectionIndicator key={run?.params.taskId ?? "global"} taskId={run?.params.taskId} />}
          <Button variant="ghost" className="icon-button theme-toggle"
            aria-label={"Switch to " + (theme === "dark" ? "light" : "dark") + " theme"}
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </Button>
        </div>
      </header>
      <main id="content" tabIndex={-1}>
        <Routes>
          <Route path="/" element={<Navigate to="/tasks" replace />} />
          <Route path="/tasks" element={<Tasks />} />
          <Route path="/tasks/:taskId" element={<RunRoute />} />
          <Route path="*" element={<StatePanel error title="Page not found" message="This address is outside the workspace."
            action={<Link to="/tasks" className="button button-secondary">Back to tasks</Link>} />} />
        </Routes>
      </main>
    </div>
  </div>;
}
