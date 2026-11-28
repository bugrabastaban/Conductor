import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, BrainCircuit, Search, Trash2 } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { deleteMemory, deleteUserMemories, getMemories, memoriesKey, taskPath, type Memory } from "../api/client";
import { Button, Modal, Skeleton, StatePanel } from "../ui";

type Target = { user: string; item?: Memory };
const isPathSegment = (value: string) => !!value && value !== "." && value !== ".." && !value.includes("/") && !value.includes("\\");
const kinds: Record<Memory["kind"], string> = { task_summary: "Task summary", approach: "Approach", preference: "Preference" };

export default function Memories() {
  const [scope, setScope] = useState({ user: "demo", text: "" });
  const [userText, setUserText] = useState(scope.user);
  const [searchText, setSearchText] = useState(scope.text);
  const [target, setTarget] = useState<Target>();
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState("");
  const lock = useRef(false);
  const trigger = useRef<HTMLElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...memoriesKey, scope.user, scope.text],
    queryFn: ({ signal }) => getMemories(scope.user, scope.text, signal),
    refetchOnMount: "always",
  });
  const mutation = useMutation({
    mutationFn: (selected: Target) => selected.item ? deleteMemory(selected.item.id) : deleteUserMemories(selected.user),
    retry: false,
  });
  const records = (query.data ?? []).filter(item => item.user_id === scope.user);
  const validBulkScope = isPathSegment(scope.user);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const user = userText.trim();
    if (user) {
      setScope({ user, text: searchText.trim() });
      setNotice("");
    }
  }

  function ask(next: Target, button: HTMLButtonElement) {
    if (lock.current || next.user !== scope.user || (!next.item && !isPathSegment(next.user)) ||
        (next.item && (next.item.user_id !== next.user || !isPathSegment(next.item.id)))) return;
    trigger.current = button;
    setFailure("");
    setNotice("");
    setTarget(next);
  }

  async function remove() {
    if (!target || lock.current) return;
    lock.current = true;
    setFailure("");
    try {
      await mutation.mutateAsync(target);
      setNotice(target.item ? "Memory deleted." : "Memories deleted for " + target.user + ".");
      setTarget(undefined);
      void client.invalidateQueries({ queryKey: [...memoriesKey, target.user] });
    } catch {
      setFailure("Could not confirm deletion. Review the memory list before retrying.");
      void client.invalidateQueries({ queryKey: [...memoriesKey, target.user] });
    } finally {
      lock.current = false;
    }
  }

  return <div className="view">
    <header className="view-header">
      <div><h1 ref={heading} tabIndex={-1}>Memory</h1><p>Browse and manage lessons saved from completed tasks.</p></div>
    </header>
    <section className="panel cohort-panel" aria-label="Search saved memories">
      <form className="filter-form memory-filters" onSubmit={apply}>
        <label className="field"><span>User ID</span><input value={userText} onChange={event => setUserText(event.target.value)} required /></label>
        <label className="field"><span>Search memories</span><input type="search" value={searchText}
          placeholder="Search lesson text" onChange={event => setSearchText(event.target.value)} /></label>
        <Button type="submit" variant="secondary" disabled={!userText.trim()}><Search size={16} aria-hidden="true" />Search</Button>
      </form>
    </section>
    <section className="panel" aria-labelledby="memories-title">
      <header className="panel-header memory-header">
        <div className="section-title"><BrainCircuit size={18} aria-hidden="true" />
          <div><h2 id="memories-title">Saved memories</h2><p>User <strong className="mono">{scope.user}</strong>
            {scope.text && " · Matching “" + scope.text + "”"}</p></div>
        </div>
        <div className="row-actions">
          <Button variant="ghost" onClick={() => void query.refetch()}>Refresh</Button>
          <Button variant="secondary" className="danger-action"
            disabled={!validBulkScope || !query.data || (!records.length && !scope.text)}
            onClick={event => ask({ user: scope.user }, event.currentTarget)}><Trash2 size={16} aria-hidden="true" />Delete all</Button>
        </div>
      </header>
      {!validBulkScope && <p className="panel-feedback muted">This user ID cannot be addressed by the bulk-delete endpoint.</p>}
      {notice && <p className="panel-feedback" role="status">{notice}</p>}
      {query.isPending ? <Skeleton label="Loading memories" /> :
        query.isError && !query.data ? <StatePanel error title="Could not load memories" message={query.error.message}
          action={<Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button>} /> :
        records.length ? <ul className="memory-list">{records.map((item, idx) => <li key={item.id}>
          <div>
            <div className="inline-meta">
              <span className="status status-pending">{kinds[item.kind]}</span>
              <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleDateString("en", { dateStyle: "medium" })}</time>
              <Link className="text-link" to={taskPath(item.task_id)}>Source run {item.task_id.slice(0, 8)} <ArrowUpRight size={14} aria-hidden="true" /></Link>
            </div>
            <p className="preserve-text">{item.text}</p>
          </div>
          <Button variant="ghost" className="icon-button danger-action" aria-label={"Delete " + kinds[item.kind].toLowerCase() + " " + (idx + 1)}
            disabled={!isPathSegment(item.id)} onClick={event => ask({ user: scope.user, item }, event.currentTarget)}>
            <Trash2 size={17} aria-hidden="true" />
          </Button>
        </li>)}</ul> :
          <StatePanel title={scope.text ? "No matching memories" : "No saved memories"}
            message={scope.text ? "Try another search for this user." : "Completed tasks with memory enabled can save lessons here."}
            action={scope.text ? <Button variant="secondary" onClick={() => {
              setSearchText(""); setScope({ user: scope.user, text: "" });
            }}>Clear search</Button> : <Link className="button button-secondary" to="/tasks">View tasks</Link>} />}
      {query.isRefetchError && <p className="panel-feedback" role="alert">Could not refresh the memory list.
        <Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button></p>}
    </section>
    {target && <Modal open title={target.item ? "Delete this memory?" : "Delete all memories?"}
      description={target.item ? "This removes one memory for user " + target.user + "."
        : "This removes all saved memories for user " + target.user + ", including memories outside the current search."}
      showClose={!mutation.isPending}
      onOpenChange={open => { if (!open && !lock.current) setTarget(undefined); }}
      restoreFocus={() => trigger.current?.isConnected ? trigger.current.focus() : heading.current?.focus()}>
      <div className="decision-dialog">
        {target.item && <p className="preserve-text">{target.item.text}</p>}
        {failure && <p className="field-error" role="alert">{failure}</p>}
        <div className="dialog-actions">
          <Button variant="secondary" disabled={mutation.isPending} onClick={() => setTarget(undefined)}>Cancel</Button>
          <Button variant="secondary" className="danger-action" disabled={mutation.isPending || !!failure}
            onClick={() => void remove()}>{mutation.isPending ? "Deleting…" : target.item ? "Confirm delete" : "Confirm delete all"}</Button>
        </div>
      </div>
    </Modal>}
  </div>;
}
