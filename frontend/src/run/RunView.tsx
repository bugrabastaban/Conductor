import { useQuery } from "@tanstack/react-query";
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Activity, ArrowLeft, Check, ChevronRight, Clipboard, Clock3, Code2, Download, FileText, GitFork, ListTree, Workflow } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";
import { useRef, useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import "@xyflow/react/dist/style.css";
import { getTask, getTrace, taskKey, traceKey, type Subtask, type SubtaskStatus, type Task, type Trace } from "../api/client";
import { Button, Modal, Skeleton, StatePanel, StatusBadge, duration, money } from "../ui";
import { activeNodes, flatten, isTerminal, mergeTrace, nodeEvents, progress, stages, type RecordedEvent } from "./trace";

const NO_EVENTS: RecordedEvent[] = [];
const stageNames = ["Plan", "Execute", "Review", "Deliver"];
const specialistLabel: Record<Subtask["specialist"], string> = {
  researcher: "Researcher", analyst: "Analyst", writer: "Writer",
};

type StepNode = Node<{
  step: Subtask; status: SubtaskStatus; counters: ReturnType<typeof progress>;
  inspect: (id: string, trigger: HTMLElement) => void;
}, "step">;

function FlowStep({ data }: NodeProps<StepNode>) {
  const { step, status, counters, inspect } = data;
  return <div className="flow-step">
    {!!step.depends_on.length && <Handle type="target" position={Position.Left} isConnectable={false} />}
    <button type="button" className="flow-step-button nodrag nopan" aria-label={"Inspect " + step.id + ", " + specialistLabel[step.specialist]}
      onClick={event => inspect(step.id, event.currentTarget)}>
      <span className="flow-step-heading"><span className="specialist">{specialistLabel[step.specialist]}</span><span className="mono muted">{step.id}</span></span>
      <span className="flow-description" title={step.description}>{step.description}</span>
      <StatusBadge status={status} />
      <span className="step-counters mono">{counters.retries} retries · {counters.revisions} revisions</span>
    </button>
    <Handle type="source" position={Position.Right} isConnectable={false} />
  </div>;
}

const nodeTypes = { step: FlowStep };

function assignedStatus(task: Task, step: Subtask, scoped: RecordedEvent[]): SubtaskStatus {
  const status = task.subtasks?.find(row => row.id === step.id)?.status ?? "pending";
  if ((status === "running" || status === "pending") && task.status === "running") {
    const active = activeNodes(scoped);
    if (active.some(trace => trace.name === "reviewer")) return "in_review";
    if (active.some(trace => trace.name === step.specialist)) return "running";
  }
  return status;
}

function PlanGraph({ task, events, inspect }: {
  task: Task; events: RecordedEvent[]; inspect: StepNode["data"]["inspect"];
}) {
  const reduced = useReducedMotion();
  const plan = task.plan;
  if (!plan) return task.status === "failed" || task.status === "rejected"
    ? <StatePanel title="No validated plan" message="This run ended before a plan was available."
        action={<Link className="button button-secondary" to="/tasks">Back to tasks</Link>} />
    : <div className="graph-wait">
        <StatePanel title="Waiting for a plan" message="Subtasks will appear after the Supervisor validates the plan." />
        <Skeleton label="Waiting for plan" rows={1} />
      </div>;

  const byId = new Map(plan.subtasks.map(step => [step.id, step]));
  const levels = new Map<string, number>();
  function level(id: string): number {
    const known = levels.get(id);
    if (known !== undefined) return known;
    const step = byId.get(id);
    const depth = Math.max(0, ...(step?.depends_on.map(dep => level(dep) + 1) ?? []));
    levels.set(id, depth);
    return depth;
  }
  const lanes = new Map<number, Subtask[]>();
  for (const step of plan.subtasks) {
    const depth = level(step.id);
    lanes.set(depth, [...(lanes.get(depth) ?? []), step]);
  }
  const nodes: StepNode[] = [];
  const edges: Edge[] = [];
  for (const [depth, lane] of lanes) {
    lane.forEach((step, index) => {
      const scoped = nodeEvents(events, step.id);
      nodes.push({
        id: step.id, type: "step", position: { x: depth * 273, y: (index - (lane.length - 1) / 2) * 170 },
        data: { step, status: assignedStatus(task, step, scoped), counters: progress(scoped), inspect },
      });
      for (const source of step.depends_on) {
        edges.push({
          id: source + "-" + step.id, source, target: step.id, type: "smoothstep",
          markerEnd: { type: MarkerType.ArrowClosed, color: "var(--line-strong)" },
        });
      }
    });
  }
  return <div className="graph-canvas" role="region" aria-label="Plan dependency graph">
    <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView
      fitViewOptions={{ padding: 0.13, maxZoom: 1 }} minZoom={0.18} maxZoom={2}
      nodesDraggable={false} nodesConnectable={false} elementsSelectable={false} nodesFocusable={false}
      edgesFocusable={false} zoomOnDoubleClick={!reduced} zoomOnScroll={false}
      proOptions={{ hideAttribution: true }}>
      <Background gap={18} size={1} color="var(--graph-dot)" />
      <Controls showInteractive={false} fitViewOptions={{ duration: 0 }} />
    </ReactFlow>
  </div>;
}

const eventNames: Partial<Record<Trace["type"], string>> = {
  task_created: "Task created", memory_retrieved: "Memory retrieved", plan_created: "Plan drafted",
  plan_validated: "Plan validation", memory_written: "Memory saved", task_finished: "Task finished",
  approval_requested: "Approval requested", approval_resolved: "Approval resolved",
};
const eventTones: Record<Trace["status"], string> = { ok: "success", warning: "warning", error: "danger", escalated: "escalated" };

function eventTitle(trace: Trace) {
  if (trace.type === "review") {
    const result = trace.meta.verdict;
    return result === "accept" ? "Review accepted" : result === "reject" ? "Review rejected" : "Reviewed";
  }
  if (trace.type === "llm_call" && trace.name === "generate") return "Model response";
  if (trace.type === "node") {
    if (trace.name === "specialist_retry") return "Retry scheduled";
    if (trace.name === "review_revision") return "Revision requested";
    return trace.name.replaceAll("_", " ") + (trace.meta.phase === "started" ? " started" : " finished");
  }
  return eventNames[trace.type] ?? trace.name.replaceAll("_", " ");
}

function Timeline({ events, onInspect, plan }: {
  events: RecordedEvent[];
  onInspect: (id: string, event: MouseEvent<HTMLButtonElement>) => void;
  plan?: Task["plan"];
}) {
  return <ol className="timeline" aria-label="Recorded events">
    {[...events].reverse().map(({ trace, historical }) => {
      const id = trace.meta.subtask_id;
      const canInspect = typeof id === "string" && plan?.subtasks.some(step => step.id === id);
      const content = <>
        <span className={"timeline-icon tone-" + eventTones[trace.status]}><Activity size={15} aria-hidden="true" /></span>
        <span className="timeline-body">
          <span className="event-name">{eventTitle(trace)}</span>
          <span className="event-detail">
            {trace.agent ?? trace.type.replaceAll("_", " ")}
            {typeof id === "string" && " · " + id}
            {trace.status !== "ok" && " · " + trace.status}
            {historical && " · Historical"}
            {trace.meta.cached === true && " · Cached"}
          </span>
        </span>
        <time className="mono" dateTime={trace.ts}>
          {new Date(trace.ts).toLocaleTimeString("en", { hour12: false })}
        </time>
      </>;
      return <li key={trace.id}>
        {canInspect ? <button type="button" className="timeline-row" onClick={event => onInspect(id, event)}>{content}</button>
          : <div className="timeline-row">{content}</div>}
      </li>;
    })}
  </ol>;
}

function TracedValue({ label, value }: { label: string; value: Trace["output"] | undefined }) {
  if (value === undefined || value === null) return null;
  const truncated = typeof value === "object" && !Array.isArray(value) && "truncated" in value && value.truncated === true;
  const text = truncated && "preview" in value && typeof value.preview === "string"
    ? value.preview : typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return <div className="trace-value"><div><strong>{label}</strong>{truncated && <span>Truncated by the backend</span>}</div><pre>{text}</pre></div>;
}

function StepDrawer({ step, task, events, close, restoreFocus, traceUnavailable }: {
  step: Subtask; task: Task; events: RecordedEvent[]; close: () => void; restoreFocus: () => void;
  traceUnavailable: boolean;
}) {
  const scoped = nodeEvents(events, step.id);
  const counters = progress(scoped);
  const evidence = scoped.filter(({ trace }) => ["review", "tool_call", "llm_call", "error"].includes(trace.type));
  return <Modal title={"Inspect " + step.id} description={specialistLabel[step.specialist]}
    open onOpenChange={value => { if (!value) close(); }} drawer restoreFocus={restoreFocus}>
    <div className="drawer-content">
      <div className="step-summary">
        <StatusBadge status={assignedStatus(task, step, scoped)} />
        <span className="mono muted">{counters.attempt ? "Attempt " + counters.attempt : "No recorded attempt"}</span>
      </div>
      <h3>Assignment</h3><p>{step.description}</p>
      <h3>Expected output</h3><p>{step.expected_output}</p>
      <h3>Tool calls, outputs, and reviews</h3>
      {evidence.length ? <div className="evidence">
        {evidence.map(({ trace, historical }) => <details key={trace.id} open={trace.type !== "llm_call"}>
          <summary><span>{eventTitle(trace)}</span><span className={"tone-" + eventTones[trace.status]}>{trace.status}</span></summary>
          <div className="evidence-body">
            <p className="mono muted">Event {trace.seq}{typeof trace.meta.attempt === "number" && " · Attempt " + trace.meta.attempt}
              {historical && " · Historical"}{trace.meta.cached === true && " · Cached"}</p>
            {trace.type === "tool_call" && <TracedValue label="Input" value={trace.input} />}
            <TracedValue label={trace.type === "review" ? "Verdict and criteria" : "Output"} value={trace.output} />
          </div>
        </details>)}
      </div> : <p className="muted">{traceUnavailable ? "Trace details are unavailable. Retry from the timeline." : "No tool results or reviews have been recorded for this subtask."}</p>}
    </div>
  </Modal>;
}

function Deliverable({ task }: { task: Task }) {
  const [message, setMessage] = useState("");
  const text = task.result;
  function download() {
    if (!text) return;
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "conductor-report-" + task.id.replace(/[^a-zA-Z0-9-]/g, "") + ".md";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
    setMessage("Report downloaded.");
  }
  async function copy() {
    if (!text) return;
    try { await navigator.clipboard.writeText(text); setMessage("Report copied."); }
    catch { setMessage("Clipboard unavailable. Select the report text or download it."); }
  }
  return <section className="panel" aria-labelledby="deliverable-title">
    <header className="panel-header report-header">
      <div className="section-title"><FileText size={18} aria-hidden="true" /><div>
        <h2 id="deliverable-title">{text && task.status !== "completed" ? "Available report" : "Final deliverable"}</h2>
        <p>{text ? "Published report" : "The report will appear here when available."}</p>
      </div></div>
      {text && <div className="row-actions">
        <Button variant="secondary" onClick={() => void copy()}><Clipboard size={15} aria-hidden="true" />Copy</Button>
        <Button variant="secondary" onClick={download}><Download size={15} aria-hidden="true" />Download</Button>
      </div>}
    </header>
    {text ? <><pre className="report-text">{text}</pre>{message && <p className="panel-feedback" role="status">{message}</p>}</> :
      <p className="panel-feedback muted">{isTerminal(task.status) ? "No report was published for this run." : "Waiting for a published report."}</p>}
  </section>;
}

export function RunView({ taskId }: { taskId: string }) {
  const [selected, setSelected] = useState<string>();
  const focus = useRef<HTMLElement>();
  const taskQuery = useQuery({ queryKey: taskKey(taskId), queryFn: ({ signal }) => getTask(taskId, signal) });
  const traceQuery = useQuery({
    queryKey: traceKey(taskId),
    queryFn: async ({ signal }) => mergeTrace([], flatten((await getTrace(taskId, signal)).roots)),
    structuralSharing: (old, next) => mergeTrace((old as RecordedEvent[] | undefined) ?? [], next as RecordedEvent[]),
  });
  const task = taskQuery.data;
  const events = traceQuery.data ?? NO_EVENTS;
  function inspect(id: string, trigger: HTMLElement) {
    focus.current = trigger;
    setSelected(id);
  }
  if (!task) return <div className="view">
    <Link className="back-link" to="/tasks"><ArrowLeft size={16} aria-hidden="true" />Tasks</Link>
    {taskQuery.isError ? <StatePanel error title="Could not load this run"
      message={taskQuery.error.message} action={<Button variant="secondary" onClick={() => void taskQuery.refetch()}>Retry</Button>} /> :
      <Skeleton label="Loading run" />}
  </div>;

  const statusStages = stages(task, events);
  const selectedStep = task.plan?.subtasks.find(step => step.id === selected);
  return <motion.div className="view run-view" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.18 }}>
    <Link className="back-link" to="/tasks"><ArrowLeft size={16} aria-hidden="true" />Back to tasks</Link>
    <header className="view-header run-header">
      <div><div className="run-id mono">Run {task.id.slice(0, 8)}</div><h1>{task.goal}</h1></div>
      <StatusBadge status={task.status} />
    </header>
    <div className="run-summary">
      <span><Clock3 size={15} aria-hidden="true" />Active duration <strong className="mono">{duration(task.totals?.duration_ms)}</strong></span>
      <span><Activity size={15} aria-hidden="true" />Cost <strong className="mono">{money(task.totals?.cost_usd)}</strong></span>
      <span><Code2 size={15} aria-hidden="true" />Tokens <strong className="mono">{((task.totals?.tokens_in ?? 0) + (task.totals?.tokens_out ?? 0)).toLocaleString("en")}</strong></span>
      <span><GitFork size={15} aria-hidden="true" />Subtasks <strong className="mono">{task.plan?.subtasks.length ?? 0}</strong></span>
    </div>
    {taskQuery.isRefetchError && <p className="run-notice" role="status">Could not refresh the run snapshot. <Button variant="secondary" onClick={() => void taskQuery.refetch()}>Retry</Button></p>}
    {task.status === "awaiting_approval" && <p className="run-notice" role="status">This run is waiting for a decision. Approval controls are reserved for T10.</p>}
    {task.error && <p className="run-notice error-notice" role="alert">Run stopped · {task.error}</p>}
    {!!task.warnings?.length && <ul className="run-notice warning-notice">{task.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul>}
    <ol className="stages" aria-label="Run stages">
      {stageNames.map((name, index) => {
        const state = statusStages[index];
        return <li key={name} className={state === "Active" ? "stage stage-active" : "stage"}>
          <span className={state === "Complete" ? "stage-icon tone-success" : "stage-icon"}>
            {state === "Complete" ? <Check size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
          </span><span><strong>{name}</strong><small>{state}</small></span>
        </li>;
      })}
    </ol>
    <div className="run-grid">
      <section className="panel" aria-labelledby="plan-title">
        <header className="panel-header">
          <div className="section-title"><Workflow size={18} aria-hidden="true" /><div>
            <h2 id="plan-title">Execution graph</h2><p>Select a subtask to inspect its evidence.</p>
          </div></div>
          {task.plan && <span className="mono muted">{Math.round(task.plan.confidence * 100)}% confidence</span>}
        </header>
        <PlanGraph task={task} events={events} inspect={inspect} />
      </section>
      <section className="panel" aria-labelledby="timeline-title">
        <header className="panel-header">
          <div className="section-title"><ListTree size={18} aria-hidden="true" /><div>
            <h2 id="timeline-title">Event timeline</h2><p>Recorded activity</p>
          </div></div>
          {!!events.length && <span className="mono muted">{events.length} events</span>}
        </header>
        {events.length ? <Timeline events={events} plan={task.plan} onInspect={(id, event) => inspect(id, event.currentTarget)} /> :
          traceQuery.isPending ? <Skeleton label="Loading event history" rows={3} /> :
          traceQuery.isError ? <StatePanel error title="Could not load events" message="Try fetching the trace again."
            action={<Button variant="secondary" onClick={() => void traceQuery.refetch()}>Retry</Button>} /> :
          <StatePanel title="No recorded events" message="Activity will appear as the backend records it."
            action={<Button variant="secondary" onClick={() => void traceQuery.refetch()}>Refresh</Button>} />}
        {events.length > 0 && traceQuery.isRefetchError && <p className="panel-feedback" role="status">
          Could not refresh event history. <Button variant="secondary" onClick={() => void traceQuery.refetch()}>Retry</Button></p>}
      </section>
    </div>
    <Deliverable task={task} />
    {selectedStep && <StepDrawer step={selectedStep} task={task} events={events}
      traceUnavailable={traceQuery.isError} close={() => setSelected(undefined)} restoreFocus={() => focus.current?.focus()} />}
  </motion.div>;
}
