import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowUpRight, CheckCheck, Clock3, Inbox, Layers3, Plus } from "lucide-react";
import { motion } from "framer-motion";
import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, createTask, listTasks, taskKey, tasksKey, type TaskStatus } from "./api/client";
import { Button, Modal, Skeleton, StatePanel, StatusBadge, duration, money, statusLabel } from "./ui";

const examples = [
  {
    label: "Cloud plan comparison",
    goal: "Compare the three cloud plans described in the knowledge pages, compute the 12-month cost for a team of 5, write a one-page recommendation, and email it to team@example.com.",
  },
  {
    label: "Rail pass recommendation",
    goal: "Write a short rail pass recommendation for someone expecting eight monthly rides using the fictional Silver Rail fares. Write the report and do not send it.",
  },
] as const;

const pageSize = 20;
const filterOptions: TaskStatus[] = ["queued", "planning", "running", "awaiting_approval", "completed", "failed", "rejected"];

export function taskGoalError(goal: string) {
  const length = [...goal.trim()].length;
  if (length < 10) return "Enter a goal with at least 10 characters.";
  if (length > 2000) return "Shorten the goal to 2,000 characters or fewer.";
}

function NewTask({ open, close, returnFocus }: { open: boolean; close: () => void; returnFocus: () => void }) {
  const [goal, setGoal] = useState("");
  const [memory, setMemory] = useState(true);
  const [invalid, setInvalid] = useState<string>();
  const input = useRef<HTMLTextAreaElement>(null);
  const submission = useRef(false);
  const client = useQueryClient();
  const navigate = useNavigate();
  const mutation = useMutation({
    mutationFn: createTask,
    retry: false,
    onSuccess: task => {
      client.setQueryData(taskKey(task.id), task);
      void client.invalidateQueries({ queryKey: tasksKey });
      navigate("/tasks/" + encodeURIComponent(task.id));
    },
    onSettled: () => { submission.current = false; },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submission.current) return;
    const problem = taskGoalError(goal);
    setInvalid(problem);
    if (problem) {
      input.current?.focus();
      return;
    }
    submission.current = true;
    mutation.mutate({ goal: goal.trim(), use_memory: memory });
  }

  return <Modal title="New task" description="Describe the work you want Conductor to plan and run."
    open={open} onOpenChange={value => { if (!value && !submission.current) close(); }}
    initialFocus={() => input.current} restoreFocus={returnFocus} showClose={!mutation.isPending}>
    <form className="task-form" onSubmit={submit} noValidate>
      <div className="field">
        <label htmlFor="task-goal">Goal</label>
        <textarea id="task-goal" ref={input} rows={5} value={goal} readOnly={mutation.isPending}
          aria-invalid={!!invalid} aria-describedby="goal-help"
          placeholder="Compare options, calculate the costs, and write a recommendation…"
          onChange={event => { setGoal(event.target.value); setInvalid(undefined); mutation.reset(); }} />
        <div id="goal-help" className={invalid ? "field-error" : "field-help"}>
          {invalid ?? ([...goal.trim()].length + " / 2,000 characters")}
        </div>
      </div>
      <div className="examples"><span>Use an example</span>
        <div>{examples.map(example => <Button key={example.label} variant="secondary" disabled={mutation.isPending}
          onClick={() => { setGoal(example.goal); setInvalid(undefined); mutation.reset(); input.current?.focus(); }}>{example.label}</Button>)}</div>
      </div>
      <label className="memory-setting">
        <span><strong>Use memory</strong><small>Retrieve and save lessons for similar tasks.</small></span>
        <input type="checkbox" checked={memory} disabled={mutation.isPending}
          onChange={event => setMemory(event.target.checked)} />
      </label>
      {mutation.error && <p role="alert" className="field-error">
        {mutation.error instanceof ApiError && mutation.error.status === 422
          ? "The server rejected this goal. Enter 10–2,000 characters and try again."
          : "Could not confirm task creation. Check the task list before submitting again."}
      </p>}
      <div className="dialog-actions">
        <Button variant="secondary" disabled={mutation.isPending} onClick={close}>Cancel</Button>
        <Button type="submit" disabled={mutation.isPending}>
          <Plus size={16} aria-hidden="true" />{mutation.isPending ? "Creating…" : "Create task"}
        </Button>
      </div>
    </form>
  </Modal>;
}

export function Tasks() {
  const [filter, setFilter] = useState<TaskStatus>();
  const [creating, setCreating] = useState(false);
  const trigger = useRef<HTMLButtonElement>();
  const query = useInfiniteQuery({
    queryKey: [...tasksKey, filter ?? "all"],
    queryFn: ({ pageParam, signal }) => listTasks({ status: filter, cursor: pageParam, limit: pageSize }, signal),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: page => page.length === pageSize ? page.at(-1)?.id : undefined,
  });
  const tasks = [...new Map(query.data?.pages.flat().map(task => [task.id, task])).values()];
  const metrics = [
    { label: "Tasks shown", value: tasks.length, icon: Layers3 },
    { label: "In progress", value: tasks.filter(task => ["queued", "planning", "running"].includes(task.status)).length, icon: Activity },
    { label: "Awaiting approval", value: tasks.filter(task => task.status === "awaiting_approval").length, icon: Clock3 },
    { label: "Completed", value: tasks.filter(task => task.status === "completed").length, icon: CheckCheck },
  ];

  return <motion.div className="view" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.18 }}>
    <header className="view-header">
      <div><h1>Tasks</h1><p>Launch work and follow it from plan to delivery.</p></div>
      <Button onClick={event => { trigger.current = event.currentTarget; setCreating(true); }} className="new-task-button">
        <Plus size={18} aria-hidden="true" />New task
      </Button>
    </header>

    {query.data && <section className="metrics" aria-label="Summary of loaded tasks">
      {metrics.map(({ label, value, icon: Icon }) => <div className="metric" key={label}>
        <div><span>{label}</span><strong>{value}</strong></div><Icon size={18} aria-hidden="true" />
      </div>)}
    </section>}

    <section className="panel" aria-labelledby="task-list-title">
      <header className="panel-header">
        <div><h2 id="task-list-title">Task runs</h2><p>Inspect progress and results for each run.</p></div>
        <label className="filter"><span className="sr-only">Filter by status</span>
          <select value={filter ?? ""} onChange={event => setFilter(filterOptions.find(status => status === event.target.value))}>
            <option value="">All statuses</option>
            {filterOptions.map(status => <option value={status} key={status}>{statusLabel(status)}</option>)}
          </select>
        </label>
      </header>
      {query.isPending ? <Skeleton label="Loading task runs" /> :
        query.isError && !query.data ? <StatePanel error title="Could not load tasks" message="Check your connection to the backend."
          action={<Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button>} /> :
        !tasks.length ? <StatePanel title={filter ? "No matching tasks" : "No tasks yet"}
          message={filter ? "Try viewing all statuses." : "Give Conductor a goal to start your first run."}
          action={<Button variant="secondary" onClick={event => {
            if (filter) setFilter(undefined);
            else { trigger.current = event.currentTarget; setCreating(true); }
          }}>
            {filter ? "Show all tasks" : <><Inbox size={16} aria-hidden="true" />Create a task</>}
          </Button>} /> :
        <div className="table-scroll">
          <table>
            <thead><tr><th scope="col">Goal</th><th scope="col">Status</th><th scope="col">Cost</th>
              <th scope="col">Duration</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
            <tbody>{tasks.map(task => <tr key={task.id}>
              <td><Link to={"/tasks/" + encodeURIComponent(task.id)} className="task-link">{task.goal}</Link>
                <time dateTime={task.created_at}>{new Date(task.created_at).toLocaleString("en", {
                  month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
                })}</time></td>
              <td><StatusBadge status={task.status} /></td><td className="mono">{money(task.totals?.cost_usd)}</td>
              <td className="mono">{duration(task.totals?.duration_ms)}</td>
              <td><ArrowUpRight className="row-arrow" size={17} aria-hidden="true" /></td>
            </tr>)}</tbody>
          </table>
        </div>}
      {query.data && query.isRefetchError && <p className="panel-feedback" role="status">Could not refresh the displayed tasks. <Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button></p>}
      {query.hasNextPage && <footer className="panel-footer">
        {query.isFetchNextPageError && <span role="alert">Could not load the next page.</span>}
        <Button variant="secondary" disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
          {query.isFetchingNextPage ? "Loading…" : query.isFetchNextPageError ? "Retry loading more" : "Load more"}
        </Button>
      </footer>}
    </section>
    {creating && <NewTask open close={() => setCreating(false)} returnFocus={() => trigger.current?.focus()} />}
  </motion.div>;
}
