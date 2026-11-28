import { useQuery } from "@tanstack/react-query";
import { Activity, BarChart3, CircleDollarSign, Clock3, Layers3 } from "lucide-react";
import { useReducedMotion } from "framer-motion";
import { useState, type FormEvent } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { analyticsKey, getAnalytics, type AnalyticsBounds, type AnalyticsSummary } from "../api/client";
import { Button, Skeleton, StatePanel, money } from "../ui";

const percentFormatter = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 2 });
const percent = (value: number) => percentFormatter.format(value);
const compactCost = (value: number) => value === 0 ? "$0" : "$" + Number(value.toPrecision(2));
const formatted = (value: number | null, format: (value: number) => string) => value === null ? "Unavailable" : format(value);
const pretty = (value: string) => value.replaceAll("_", " ").replace(/^./, first => first.toUpperCase());

function Series({ title, description, entries, rate = false }: {
  title: string; description: string; entries: Record<string, number | null>; rate?: boolean;
}) {
  const rows = Object.entries(entries).map(([key, value]) => ({ name: pretty(key), value }));
  const measured = rows.filter(row => row.value !== null);
  const format = rate ? percent : money;
  const reduced = useReducedMotion();

  return <section className="panel chart-panel" aria-label={title}>
    <header className="panel-header"><div><h2>{title}</h2><p>{description}</p></div></header>
    {measured.length ? <>
      <div className="chart-plot" style={{ height: "calc(3.75rem + " + measured.length + " * var(--s6))" }}>
        <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 360, height: 212 }}>
          <BarChart data={measured} layout="vertical" margin={{ top: 10, right: 20, bottom: 5, left: 4 }}
            aria-label={title + " bar chart"} accessibilityLayer>
            <CartesianGrid horizontal={false} stroke="var(--line)" />
            <XAxis type="number" domain={rate ? [0, 1] : undefined} tickCount={5} minTickGap={12}
              axisLine={false} tickLine={false} tick={{ fill: "var(--muted)", fontSize: 11 }}
              tickFormatter={rate ? percent : compactCost} />
            <YAxis type="category" dataKey="name" width={132} axisLine={false} tickLine={false}
              tick={{ fill: "var(--text)", fontSize: 11 }} />
            <Tooltip cursor={{ fill: "var(--hover)" }} contentStyle={{
              background: "var(--surface)", color: "var(--text)", border: "1px solid var(--line-strong)",
            }} itemStyle={{ color: "var(--text)" }} formatter={value => typeof value === "number" ? format(value) : "Unavailable"} />
            <Bar dataKey="value" name={rate ? "Share of tasks" : "Cost (USD)"} fill="var(--chart-accent)"
              radius={[0, 4, 4, 0]} maxBarSize={18} isAnimationActive={!reduced} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="inspect-block chart-data">
        <summary>View data</summary>
        <dl className="chart-legend">{rows.map(row => <div key={row.name}>
          <dt>{row.name}</dt><dd className="mono">{formatted(row.value, format)}</dd>
        </div>)}</dl>
      </details>
    </> : <div className="chart-empty">
      <span className="state-icon"><BarChart3 size={18} aria-hidden="true" /></span>
      <p>{rows.length ? "Unavailable for this cohort" : "No recorded data for this cohort"}</p>
    </div>}
  </section>;
}

function UnavailableChart({ title, message }: { title: string; message: string }) {
  return <section className="panel chart-panel" aria-label={title}>
    <header className="panel-header"><div><h2>{title}</h2></div></header>
    <div className="chart-empty">
      <span className="state-icon"><Clock3 size={18} aria-hidden="true" /></span>
      <div><strong>Unavailable</strong><p>{message}</p></div>
    </div>
  </section>;
}

function Summary({ data, reset }: { data: AnalyticsSummary; reset: () => void }) {
  const cards = [
    { label: "Tasks", value: data.total_tasks.toLocaleString("en"), hint: data.terminal_tasks + " terminal", icon: Layers3 },
    { label: "Success rate", value: formatted(data.success_rate, percent), hint: "Of terminal tasks", icon: Activity },
    { label: "Mean cost", value: formatted(data.mean_cost_usd_per_task, money), hint: "USD per task", icon: CircleDollarSign },
    { label: "Escalation rate", value: formatted(data.escalation_rate, percent), hint: "Of all tasks with a blocking approval", icon: BarChart3 },
  ];
  return <>
    <section className="metrics analytics-metrics" aria-label="Analytics summary">
      {cards.map(({ label, value, hint, icon: Icon }) => <div className="metric" key={label}>
        <div><span>{label}</span><strong>{value}</strong><small>{hint}</small></div><Icon size={18} aria-hidden="true" />
      </div>)}
    </section>
    {!data.total_tasks && <StatePanel title="No tasks in this period" message="Choose a broader period or run a task."
      action={<Button variant="secondary" onClick={reset}>Show all dates</Button>} />}
    <div className="charts-grid">
      <Series title="Cost by agent" description="Attributed LLM cost in USD" entries={data.cost_usd_by_agent} />
      <Series title="Escalations by trigger" description="Share of tasks with each recorded approval trigger"
        entries={data.escalation_rate_by_trigger} rate />
      <UnavailableChart title="Latency p50 / p95 by event type" message="The summary provides task duration percentiles only." />
      <UnavailableChart title="Tasks over time" message="The summary does not include time buckets." />
    </div>
  </>;
}

export default function Analytics() {
  const [from, setFrom] = useState("");
  const [before, setBefore] = useState("");
  const [bounds, setBounds] = useState<AnalyticsBounds>({});
  const [validation, setValidation] = useState("");
  const query = useQuery({ queryKey: [...analyticsKey, bounds], queryFn: ({ signal }) => getAnalytics(bounds, signal) });

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (from && before && from >= before) {
      setValidation("Choose an end date after the start date.");
      return;
    }
    setValidation("");
    setBounds({ ...(from ? { from: from + "T00:00:00Z" } : {}), ...(before ? { to: before + "T00:00:00Z" } : {}) });
  }

  function reset() {
    setFrom("");
    setBefore("");
    setValidation("");
    setBounds({});
    if (!bounds.from && !bounds.to) void query.refetch();
  }

  return <div className="view">
    <header className="view-header"><div><h1>Analytics</h1><p>Usage and outcomes for tasks created in the selected period.</p></div></header>
    <section className="panel cohort-panel" aria-label="Filter analytics by task creation date">
      <form className="filter-form" onSubmit={apply}>
        <label className="field"><span>From (UTC)</span><input type="date" value={from} onChange={event => setFrom(event.target.value)} /></label>
        <label className="field"><span>Before (UTC)</span><input type="date" value={before} onChange={event => setBefore(event.target.value)} /></label>
        <Button type="submit" variant="secondary">Apply dates</Button>
        <Button variant="ghost" onClick={reset}>Clear</Button>
      </form>
      {validation && <p className="field-error" role="alert">{validation}</p>}
      {(bounds.from || bounds.to) && <p className="filter-context">Task creation in UTC
        {bounds.from && " · From " + bounds.from.slice(0, 10)}{bounds.to && " · Before " + bounds.to.slice(0, 10)}</p>}
    </section>
    {query.isPending ? <Skeleton label="Loading analytics" /> :
      query.isError && !query.data ? <StatePanel error title="Could not load analytics" message={query.error.message}
        action={<Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button>} /> :
      query.data && <>
        {query.isRefetchError && <p className="run-notice" role="alert">Could not refresh analytics.
          <Button variant="secondary" onClick={() => void query.refetch()}>Retry</Button></p>}
        <Summary data={query.data} reset={reset} />
      </>}
  </div>;
}
