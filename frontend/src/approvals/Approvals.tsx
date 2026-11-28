import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Check, Clock3, Code2, Pencil, ShieldCheck, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  ApiError, analyticsKey, approvalKey, approvalsKey, getApproval, resolveApproval,
  taskKey, taskPath, tasksKey, type Approval, type Resolution,
} from "../api/client";
import { actionable, approvalList } from "../api/queries";
import { Button, Modal, Skeleton, StatePanel } from "../ui";
import { approvalTitles, decisionEffects, initialPayload, jsonText, parseModification } from "./payload";

const pathFor = (id: string) => "/approvals/" + encodeURIComponent(id);
const labels = { approve: "Approve", modify: "Modify", reject: "Reject" };
const dateLabel = (stamp: string) => new Date(stamp).toLocaleString("en", { dateStyle: "medium", timeStyle: "short" });
const shortcutKey = "conductor-approval-shortcuts";

function editableTarget(target: EventTarget | null) {
  return target instanceof Element && !!target.closest("textarea, input, select, [role='textbox'], [contenteditable]:not([contenteditable='false'])");
}

function DecisionForm({ approval }: { approval: Approval }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(() => jsonText(initialPayload(approval)));
  const [note, setNote] = useState("");
  const [validation, setValidation] = useState("");
  const [serverFeedback, setServerFeedback] = useState("");
  const [conflict, setConflict] = useState(false);
  const [shortcuts, setShortcuts] = useState(() => {
    try { return localStorage.getItem(shortcutKey) !== "off"; }
    catch { return true; }
  });
  const [confirm, setConfirm] = useState<Resolution>();
  const submitLock = useRef(false);
  const returnFocus = useRef<HTMLElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const allowed = actionable(approval) && !conflict;
  const modifyButton = useRef<HTMLButtonElement>(null);
  const approveButton = useRef<HTMLButtonElement>(null);
  const rejectButton = useRef<HTMLButtonElement>(null);
  const mutation = useMutation({ mutationFn: (body: Resolution) => resolveApproval(approval.id, body), retry: false });

  useEffect(() => { if (editing) editor.current?.focus(); }, [editing]);
  useEffect(() => {
    if (!shortcuts || !allowed || confirm || mutation.isPending) return;
    function shortcut(event: KeyboardEvent) {
      if (event.defaultPrevented || event.repeat || event.ctrlKey || event.altKey || event.metaKey ||
          editableTarget(event.target) || document.querySelector("[role='dialog']")) return;
      const button = { a: approveButton, m: modifyButton, r: rejectButton }[event.key.toLowerCase()];
      if (!button?.current) return;
      event.preventDefault();
      button.current.click();
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [allowed, confirm, mutation.isPending, shortcuts]);

  function openConfirmation(decision: Resolution["decision"], trigger: HTMLButtonElement) {
    if (!allowed || submitLock.current) return;
    const text = note.trim();
    let body: Resolution = { decision, ...(text ? { note: text } : {}) };
    if (decision === "modify") {
      const result = parseModification(approval, draft);
      if (result.error !== undefined) {
        setValidation(result.error);
        editor.current?.focus();
        return;
      }
      body = { ...body, payload: result.payload };
    }
    setValidation("");
    setServerFeedback("");
    returnFocus.current = trigger;
    setConfirm(body);
  }

  async function submit() {
    if (!confirm || !allowed || submitLock.current) return;
    submitLock.current = true;
    try {
      const resolved = await mutation.mutateAsync(confirm);
      await queryClient.cancelQueries({ queryKey: approvalKey(approval.id) });
      queryClient.setQueryData(approvalKey(approval.id), resolved);
      setConfirm(undefined);
      void queryClient.invalidateQueries({ queryKey: approvalsKey });
      void queryClient.invalidateQueries({ queryKey: taskKey(approval.task_id) });
      void queryClient.invalidateQueries({ queryKey: tasksKey });
      void queryClient.invalidateQueries({ queryKey: analyticsKey });
    } catch (error) {
      setConfirm(undefined);
      if (error instanceof ApiError && error.status === 409) {
        setConflict(true);
        setServerFeedback("This approval was already resolved. Check the recorded decision.");
        void queryClient.invalidateQueries({ queryKey: approvalsKey });
        void queryClient.invalidateQueries({ queryKey: taskKey(approval.task_id) });
      } else if (error instanceof ApiError && error.status === 422) {
        setServerFeedback(confirm.decision === "modify"
          ? "The server rejected these changes. Check the replacement values and limits, then review and try again."
          : "The server could not validate this decision. Refresh the approval and review its current action.");
      } else {
        setServerFeedback("Could not confirm the decision. Refresh this approval before submitting another decision.");
        void queryClient.invalidateQueries({ queryKey: approvalsKey });
      }
    } finally {
      submitLock.current = false;
    }
  }

  const effect = confirm && decisionEffects[approval.trigger][
    confirm.decision === "approve" ? 0 : confirm.decision === "modify" ? 1 : 2
  ];

  return <div className="approval-body">
    <h2 ref={heading} tabIndex={-1}>{approvalTitles[approval.trigger]}</h2>
    <p className="approval-goal">{approval.context.goal}</p>
    <div className="inline-meta">
      <span className={"status " + (actionable(approval) ? "status-escalated" : "status-pending")}>
        {approval.level === "notify" ? "Notification" : approval.status === "resolved" ? "Resolved" : "Pending"}
      </span>
      <span>{dateLabel(approval.created_at)}</span>
      {approval.subtask_id && <span className="mono">{approval.subtask_id}</span>}
      <Link className="text-link" to={taskPath(approval.task_id)}>Open run <ArrowUpRight size={14} aria-hidden="true" /></Link>
    </div>
    <section className="approval-section">
      <h3>Reason for approval</h3>
      <p>{approval.reasoning}</p>
      <details className="inspect-block">
        <summary>Task context</summary>
        <pre className="json-block" tabIndex={0} aria-label="Task context JSON">{jsonText({ plan: approval.context.plan ?? null,
          step: approval.context.step, completed_subtasks: approval.context.completed_subtasks ?? [] })}</pre>
      </details>
      <details className="inspect-block">
        <summary>Related memories ({approval.related_memories.length})</summary>
        {approval.related_memories.length
          ? <ul className="related-list">{approval.related_memories.map(memory =>
            <li key={memory.id}><strong>{memory.kind.replaceAll("_", " ")}</strong><p>{memory.text}</p></li>)}</ul>
          : <p className="muted">No related memories.</p>}
      </details>
    </section>
    <section className="approval-section">
      <h3>Proposed action</h3>
      <pre className="json-block" tabIndex={0} aria-label="Proposed action JSON">{jsonText(approval.proposed_action)}</pre>
      {approval.decision && <div className="decision-record">
        <strong>Decision: {labels[approval.decision]}</strong>
        {approval.note && <p>{approval.note}</p>}
        {approval.decision === "modify" && <>
          <h4>Approved replacement</h4>
          <pre className="json-block" tabIndex={0} aria-label="Approved replacement JSON">{jsonText(approval.payload ?? null)}</pre>
        </>}
      </div>}
    </section>
    {serverFeedback && <p role="alert" className="run-notice error-notice">{serverFeedback}</p>}
    {allowed && <section className="approval-section">
      <div className="field">
        <label htmlFor={id + "-note"}>Decision note <span className="muted">(optional)</span></label>
        <textarea id={id + "-note"} rows={2} value={note} maxLength={2000}
          onChange={event => setNote(event.target.value)} />
      </div>
      {editing && <div className="field replacement">
        <label htmlFor={id + "-payload"}><Code2 size={16} aria-hidden="true" /> Replacement JSON</label>
        <textarea ref={editor} id={id + "-payload"} className="mono" rows={8} spellCheck={false}
          aria-invalid={!!validation} aria-describedby={validation ? id + "-error" : undefined}
          value={draft} onChange={event => { setDraft(event.target.value); setValidation(""); }} />
        {validation && <p className="field-error" role="alert" id={id + "-error"}>{validation}</p>}
        <div className="row-actions">
          <Button variant="secondary" onClick={() => { setEditing(false); modifyButton.current?.focus(); }}>Close editor</Button>
          <Button onClick={event => openConfirmation("modify", event.currentTarget)}>Review changes</Button>
        </div>
      </div>}
      <div className="approval-actions">
        <Button ref={approveButton} aria-keyshortcuts={shortcuts ? "A" : undefined}
          onClick={event => openConfirmation("approve", event.currentTarget)}>
          <Check size={17} aria-hidden="true" />Approve
        </Button>
        <Button ref={modifyButton} aria-keyshortcuts={shortcuts ? "M" : undefined} variant="secondary" onClick={() => {
          setEditing(true);
          editor.current?.focus();
        }}><Pencil size={16} aria-hidden="true" />Modify</Button>
        <Button ref={rejectButton} aria-keyshortcuts={shortcuts ? "R" : undefined} variant="secondary" className="danger-action"
          onClick={event => openConfirmation("reject", event.currentTarget)}><X size={17} aria-hidden="true" />Reject</Button>
      </div>
      <label className="shortcut-setting"><input type="checkbox" checked={shortcuts} onChange={event => {
        const enabled = event.target.checked;
        setShortcuts(enabled);
        try { localStorage.setItem(shortcutKey, enabled ? "on" : "off"); } catch { /* Storage can be disabled. */ }
      }} /> Enable A, M, and R shortcuts</label>
    </section>}
    {confirm && allowed && <Modal open title={"Confirm " + (confirm.decision === "modify" ? "modification" : "decision")}
      description={effect ?? ""} showClose={!mutation.isPending}
      onOpenChange={open => { if (!open && !submitLock.current) setConfirm(undefined); }}
      restoreFocus={() => returnFocus.current?.isConnected ? returnFocus.current.focus() : heading.current?.focus()}>
      <div className="decision-dialog">
        {confirm.decision === "modify" && <pre className="json-block" tabIndex={0}
          aria-label="Replacement JSON preview">{jsonText(confirm.payload ?? null)}</pre>}
        {confirm.note && <p className="preserve-text">{confirm.note}</p>}
        <div className="dialog-actions">
          <Button variant="secondary" disabled={mutation.isPending} onClick={() => setConfirm(undefined)}>Cancel</Button>
          <Button disabled={mutation.isPending} onClick={() => void submit()}>
            {mutation.isPending ? "Submitting…" : "Confirm " + labels[confirm.decision].toLowerCase()}
          </Button>
        </div>
      </div>
    </Modal>}
  </div>;
}

export default function Approvals() {
  const { approvalId } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const filter = params.get("view") === "resolved" ? "resolved" : "pending";
  const queue = useQuery(approvalList(filter));
  const detail = useQuery({
    queryKey: approvalKey(approvalId ?? ""),
    queryFn: ({ signal }) => getApproval(approvalId ?? "", signal),
    enabled: !!approvalId,
    gcTime: 0,
  });
  const rows = (queue.data ?? [])
    .filter(row => filter === "resolved" || actionable(row))
    .slice().sort((a, b) => b.created_at.localeCompare(a.created_at));

  return <div className="view">
    <header className="view-header">
      <div><h1>Approvals</h1><p>Review the actions and plans waiting for your decision.</p></div>
    </header>
    <div className="approval-layout">
      <section className="panel" aria-labelledby="approval-queue">
        <header className="panel-header"><div><h2 id="approval-queue">Queue</h2></div></header>
        <div className="segmented" aria-label="Approval status">
          <Button variant="ghost" aria-pressed={filter === "pending"} onClick={() => setParams({})}>Pending</Button>
          <Button variant="ghost" aria-pressed={filter === "resolved"} onClick={() => setParams({ view: "resolved" })}>Resolved</Button>
        </div>
        {queue.isPending ? <Skeleton label="Loading approvals" rows={3} /> :
          queue.isError ? <StatePanel error title="Could not load approvals" message="Retry loading the queue."
            action={<Button variant="secondary" onClick={() => void queue.refetch()}>Retry</Button>} /> :
          rows.length ? <ul className="approval-list">{rows.map(approval =>
            <li key={approval.id}><Link to={pathFor(approval.id) + (filter === "resolved" ? "?view=resolved" : "")}
              aria-current={approval.id === approvalId ? "page" : undefined} className="approval-row">
              <span className="approval-row-icon"><Clock3 size={17} aria-hidden="true" /></span>
              <span><strong>{approvalTitles[approval.trigger]}</strong>
                <small>{approval.subtask_id ? approval.subtask_id + " · " : ""}Run {approval.task_id.slice(0, 8)}</small>
                <small>{dateLabel(approval.created_at)}</small></span>
            </Link></li>)}</ul> : <StatePanel title={filter === "pending" ? "No pending approvals" : "No resolved approvals"}
            message={filter === "pending" ? "New requests will appear here." : "Resolved decisions and notifications appear here."}
            action={<Button variant="secondary" onClick={() => void queue.refetch()}>Refresh</Button>} />}
      </section>
      <section className="panel approval-detail" aria-label="Approval detail">
        {approvalId ? detail.isPending ? <Skeleton label="Loading approval" /> :
          detail.isError && !detail.data ? <StatePanel error title="Could not load this approval" message={detail.error.message}
            action={<Button variant="secondary" onClick={() => void detail.refetch()}>Retry</Button>} /> :
          detail.data && <>
            {detail.isRefetchError && <p className="panel-feedback" role="alert">Could not refresh the approval.
              <Button variant="secondary" onClick={() => void detail.refetch()}>Retry</Button></p>}
            <DecisionForm key={detail.data.id} approval={detail.data} />
          </> : <StatePanel title="Select an approval" message="Open a request to review its proposed action."
          action={rows[0] ? <Button variant="secondary" onClick={() => navigate(pathFor(rows[0]!.id) +
            (filter === "resolved" ? "?view=resolved" : ""))}><ShieldCheck size={16} aria-hidden="true" />Open latest</Button>
            : <Link className="button button-secondary" to="/tasks">View tasks</Link>} />}
      </section>
    </div>
  </div>;
}
