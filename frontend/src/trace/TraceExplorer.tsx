import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, ChevronDown, ChevronRight, ListTree } from "lucide-react";
import { Fragment, useMemo, useState, type CSSProperties } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getTask, listTasks, taskKey, taskPath, tasksKey, type Trace } from "../api/client";
import { useTaskTrace } from "../api/queries";
import type { RecordedEvent } from "../run/trace";
import { Button, EvidenceValue, Skeleton, StatePanel, duration, money } from "../ui";
import { traceRows } from "./tree";

const EMPTY: RecordedEvent[] = [];
const pageSize = 25;
const rowLimit = 100;
const statusOptions = {
  ok: ["OK", "success"], warning: ["Warning", "warning"],
  error: ["Error", "danger"], escalated: ["Escalated", "escalated"],
} as const;
const number = (value?: number | null) => typeof value === "number" && Number.isFinite(value) ? value : undefined;
const format = (value: number | null | undefined, formatter: (n: number) => string) =>
  number(value) === undefined ? <span aria-label="Unavailable">—</span> : formatter(value!);

function TraceEvidence({ trace }: { trace: Trace }) {
  return <div className="trace-evidence">
    <p className="inline-meta mono">Event {trace.seq}{trace.prompt_version && " · Prompt " + trace.prompt_version}
      {trace.meta.billable === true && " · Billable"}
      {trace.meta.billable === false && " · Non-billable"}
    </p>
    {trace.input == null && trace.output == null && <p className="muted">No input or output was recorded.</p>}
    <EvidenceValue label={trace.type === "llm_call" ? "Prompt" : "Input"} value={trace.input} />
    <EvidenceValue label={trace.type === "llm_call" ? "Response" : "Output"} value={trace.output} />
  </div>;
}

function TraceTable({ events }: { events: RecordedEvent[] }) {
  const [status, setStatus] = useState<Trace["status"] | "">("");
  const [agent, setAgent] = useState("");
  const [expanded, setExpanded] = useState(new Map<string, boolean>());
  const [inspected, setInspected] = useState<string>();
  const [limit, setLimit] = useState(rowLimit);
  const agents = useMemo(() => [...new Set(events.flatMap(({ trace }) => trace.agent ? [trace.agent] : []))].sort(), [events]);
  const rows = useMemo(() => traceRows(events, status, agent, expanded), [events, status, agent, expanded]);

  function resetFilters() {
    setStatus("");
    setAgent("");
    setExpanded(new Map());
    setLimit(rowLimit);
  }

  return <section className="panel" aria-labelledby="tree-title">
    <header className="panel-header trace-header">
      <div className="section-title"><ListTree size={18} aria-hidden="true" />
        <div><h2 id="tree-title">Trace events</h2><p>{events.length} recorded {events.length === 1 ? "event" : "events"}</p></div>
      </div>
      <div className="row-actions">
        <label className="filter"><span className="sr-only">Filter by agent</span><select value={agent}
          onChange={event => { setAgent(event.target.value); setExpanded(new Map()); setLimit(rowLimit); }}>
          <option value="">All agents</option>{agents.map(name => <option key={name} value={name}>{name}</option>)}
        </select></label>
        <label className="filter"><span className="sr-only">Filter by status</span><select value={status}
          onChange={event => { setStatus(event.target.value as Trace["status"] | ""); setExpanded(new Map()); setLimit(rowLimit); }}>
          <option value="">All statuses</option>{Object.entries(statusOptions).map(([value, [label]]) =>
            <option key={value} value={value}>{label}</option>)}
        </select></label>
      </div>
    </header>
    {!rows.length ? <StatePanel title="No matching events" message="Change the filters to see more events."
      action={<Button variant="secondary" onClick={resetFilters}>Clear filters</Button>} /> :
      <div className="table-scroll"><table className="trace-table">
        <thead><tr>{["Name", "Agent", "Status", "Latency", "Tokens", "Cost"].map(name => <th key={name} scope="col">{name}</th>)}</tr></thead>
        <tbody>{rows.slice(0, limit).map(({ event: { trace, historical }, depth, hasChildren, open, context }) => {
          const [label, tone] = statusOptions[trace.status];
          const name = trace.name.replaceAll("_", " ");
          const incoming = number(trace.tokens_in);
          const outgoing = number(trace.tokens_out);
          return <Fragment key={trace.id}>
            <tr>
              <td>
                <div className="trace-name" style={{ "--tree-depth": depth } as CSSProperties}>
                  {hasChildren ? <Button variant="ghost" className="tree-control" aria-expanded={open}
                    aria-label={(open ? "Collapse" : "Expand") + " " + name + " #" + trace.seq}
                    onClick={() => setExpanded(previous => new Map(previous).set(trace.id, !open))}>
                    {open ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} aria-hidden="true" />}
                  </Button> : <span className="tree-control-placeholder" aria-hidden="true" />}
                  <div>
                    <Button variant="ghost" className="trace-inspect" aria-expanded={inspected === trace.id}
                      onClick={() => setInspected(inspected === trace.id ? undefined : trace.id)}>
                      {name}<span className="sr-only"> #{trace.seq} evidence</span>
                    </Button>
                    <span className="trace-caption">#{trace.seq}{context && " · Ancestor"}{historical && " · Historical"}
                      {trace.meta.cached === true && " · Cached"}</span>
                  </div>
                </div>
              </td>
              <td>{trace.agent ?? "—"}</td>
              <td><span className={"status status-" + tone}>{label}</span></td>
              <td className="mono">{format(trace.latency_ms, duration)}</td>
              <td className="mono">{incoming === undefined || outgoing === undefined ? <span aria-label="Unavailable">—</span> :
                <span title={incoming + " input / " + outgoing + " output"}>{(incoming + outgoing).toLocaleString("en")}</span>}</td>
              <td className="mono">{format(trace.cost_usd, money)}</td>
            </tr>
            {inspected === trace.id && <tr className="evidence-row"><td colSpan={6}><TraceEvidence trace={trace} /></td></tr>}
          </Fragment>;
        })}</tbody>
      </table></div>}
    {rows.length > limit && <footer className="panel-footer">
      <span className="muted">Showing {limit} of {rows.length} visible events</span>
      <Button variant="secondary" onClick={() => setLimit(limit + rowLimit)}>Show more events</Button>
    </footer>}
  </section>;
}

function SelectedTrace({ taskId }: { taskId: string }) {
  const query = useTaskTrace(taskId);
  if (query.isPending) return <Skeleton label="Loading trace events" />;
  if (query.isError && !query.data) return <StatePanel error title="Could not load the trace" message={query.error.message}
    action={<Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button>} />;
  return <>
    {query.isRefetchError && <p className="run-notice" role="alert">Could not refresh the trace.
      <Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button></p>}
    {query.data?.length ? <TraceTable events={query.data ?? EMPTY} /> :
      <StatePanel title="No trace events yet" message="Recorded events will appear when the task starts."
        action={<Button variant="secondary" onClick={() => void query.refetch()}>Refresh</Button>} />}
  </>;
}

export default function TraceExplorer() {
  const { taskId } = useParams();
  const navigate = useNavigate();
  const tasks = useInfiniteQuery({
    queryKey: [...tasksKey, "trace-picker"],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) => listTasks({ limit: pageSize, cursor: pageParam }, signal),
    getNextPageParam: last => last.length === pageSize ? last.at(-1)?.id : undefined,
  });
  const selected = useQuery({
    queryKey: taskKey(taskId ?? ""), queryFn: ({ signal }) => getTask(taskId ?? "", signal), enabled: !!taskId,
  });
  const options = [...new Map(tasks.data?.pages.flat().map(task => [task.id, task])).values()];

  return <div className="view">
    <header className="view-header">
      <div><h1>Trace Explorer</h1><p>Inspect the recorded events for a run.</p></div>
      {taskId && <Link to={taskPath(taskId)} className="button button-secondary">Open run <ArrowUpRight size={16} aria-hidden="true" /></Link>}
    </header>
    <section className="panel trace-picker" aria-label="Choose a task">
      <label className="field"><span>Task</span><select value={taskId ?? ""} onChange={event =>
        navigate(event.target.value ? "/trace/" + encodeURIComponent(event.target.value) : "/trace")}>
        <option value="">{tasks.isPending ? "Loading tasks…" : "Select a task"}</option>
        {taskId && !options.some(task => task.id === taskId) &&
          <option value={taskId}>{selected.data?.goal ?? "Run " + taskId.slice(0, 8)}</option>}
        {options.map(task => <option key={task.id} value={task.id}>{task.goal}</option>)}
      </select></label>
      {tasks.hasNextPage && <Button variant="secondary" disabled={tasks.isFetchingNextPage}
        onClick={() => void tasks.fetchNextPage()}>{tasks.isFetchingNextPage ? "Loading…" : "Load more tasks"}</Button>}
      {tasks.isError && <div role="alert">Could not load task options. <Button variant="secondary"
        onClick={() => void (tasks.isFetchNextPageError ? tasks.fetchNextPage() : tasks.refetch())}>Retry</Button></div>}
    </section>
    {taskId ? <SelectedTrace key={taskId} taskId={taskId} /> :
      <StatePanel title="Choose a run" message="Select a task above to inspect its trace."
        action={<Link to="/tasks" className="button button-secondary">View tasks</Link>} />}
  </div>;
}
