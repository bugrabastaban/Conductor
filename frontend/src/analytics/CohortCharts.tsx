import { useReducedMotion } from "framer-motion";
import { Clock3 } from "lucide-react";
import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { AnalyticsSummary } from "../api/client";

const DAY_MS = 86_400_000;
const integer = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });
const milliseconds = new Intl.NumberFormat("en", { maximumSignificantDigits: 6 });
const shortDate = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" });
const tick = { fill: "var(--muted)", fontSize: 11 };
const tooltipStyle = { background: "var(--surface)", color: "var(--text)", border: "1px solid var(--line-strong)" };
const labelForEvent = (kind: string) => kind === "llm_call" ? "LLM call"
  : kind.replaceAll("_", " ").replace(/^./, first => first.toUpperCase());

function ChartPanel({ title, description, state, children }: {
  title: string; description: string; state?: string; children: ReactNode;
}) {
  return <section className="panel chart-panel" aria-label={title}>
    <header className="panel-header"><div><h2>{title}</h2><p>{description}</p></div></header>
    {state ? <div className="chart-empty">
      <span className="state-icon"><Clock3 size={18} aria-hidden="true" /></span><p>{state}</p>
    </div> : children}
  </section>;
}

function ChartTable({ title, columns, children }: { title: string; columns: string[]; children: ReactNode }) {
  return <details className="inspect-block chart-data">
    <summary>View data</summary>
    <div className="chart-table-scroll" role="region" aria-label={title + " data"} tabIndex={0}>
      <table className="chart-table">
        <thead><tr>{columns.map(column => <th key={column} scope="col">{column}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  </details>;
}

export function EventLatencyChart({ series }: { series?: AnalyticsSummary["latency_by_event_type"] }) {
  const reduced = useReducedMotion();
  const rows = (series ?? []).map(row => ({ ...row, label: labelForEvent(row.event_type) }));
  const title = "Latency p50 / p95 by event type";
  const state = !series ? "Unavailable" : rows.length === 0 ? "No eligible latency samples" : undefined;
  return <ChartPanel title={title} description="Recorded execution latency in milliseconds" state={state}>
    <ul className="chart-key" aria-label="Latency series">
      <li><span className="chart-swatch chart-swatch-outline" aria-hidden="true" />p50</li>
      <li><span className="chart-swatch" aria-hidden="true" />p95</li>
    </ul>
    <div className="chart-plot" style={{ height: "calc(4rem + " + rows.length + " * var(--s9))" }}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 360, height: 180 }}>
        <BarChart data={rows} layout="vertical" barGap={4} margin={{ top: 6, right: 22, bottom: 5, left: 4 }}
          aria-label="Event latency grouped bar chart" accessibilityLayer>
          <CartesianGrid horizontal={false} stroke="var(--line)" />
          <XAxis type="number" tickCount={4} minTickGap={15} axisLine={false} tickLine={false} tick={tick}
            tickFormatter={value => milliseconds.format(value) + " ms"} />
          <YAxis type="category" dataKey="label" width={70} tickLine={false} axisLine={false} tick={tick} />
          <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "var(--hover)" }} itemStyle={{ color: "var(--text)" }}
            formatter={value => typeof value === "number" ? milliseconds.format(value) + " ms" : "Unavailable"}
            isAnimationActive={reduced === false} />
          <Bar dataKey="p50_ms" name="p50" fill="var(--surface)" stroke="var(--chart-accent)" strokeWidth={2}
            maxBarSize={14} isAnimationActive={reduced === false} />
          <Bar dataKey="p95_ms" name="p95" fill="var(--chart-accent)" maxBarSize={14} isAnimationActive={reduced === false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
    <ChartTable title={title} columns={["Event", "p50 (ms)", "p95 (ms)", "Samples"]}>
      {rows.map(row => <tr key={row.event_type}>
        <th scope="row">{row.label}</th>
        <td className="mono">{milliseconds.format(row.p50_ms)}</td>
        <td className="mono">{milliseconds.format(row.p95_ms)}</td>
        <td className="mono">{integer.format(row.sample_count)}</td>
      </tr>)}
    </ChartTable>
  </ChartPanel>;
}

export function TaskVolumeChart({ series }: { series?: AnalyticsSummary["tasks_over_time"] }) {
  const reduced = useReducedMotion();
  const buckets = series ?? [];
  const points: { day: number; count: number | null }[] = [];
  for (const row of buckets) {
    const day = Date.parse(row.date + "T00:00:00Z") / DAY_MS;
    const previous = points.at(-1);
    if (previous && day > previous.day + 1) points.push({ day: previous.day + 1, count: null });
    points.push({ day, count: row.count });
  }
  const single = points.length === 1 ? points[0] : undefined;
  const title = "Tasks over time";
  const state = !series ? "Unavailable" : buckets.length === 0 ? "No tasks in this period" : undefined;
  return <ChartPanel title={title} description="Daily task creation counts (UTC)" state={state}>
    <div className="chart-plot daily-plot">
      <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 360, height: 176 }}>
        <LineChart data={points} margin={{ top: 10, right: 28, bottom: 5, left: 10 }}
          aria-label="Daily task counts line chart" accessibilityLayer>
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis type="number" dataKey="day" domain={single ? [single.day - .5, single.day + .5] : ["dataMin", "dataMax"]}
            ticks={single ? [single.day] : undefined} allowDecimals={false} minTickGap={18}
            tickCount={4} tickLine={false} axisLine={false} tick={tick}
            tickFormatter={day => shortDate.format(day * DAY_MS)} />
          <YAxis type="number" width={42} allowDecimals={false} domain={[0, "auto"]} tickCount={4}
            tickLine={false} axisLine={false} tick={tick} tickFormatter={value => integer.format(value)} />
          <Tooltip contentStyle={tooltipStyle} itemStyle={{ color: "var(--text)" }}
            labelFormatter={day => day != null && Number.isFinite(Number(day))
              ? new Date(Number(day) * DAY_MS).toISOString().slice(0, 10) + " UTC" : ""}
            formatter={value => typeof value === "number" ? integer.format(value) : "Unavailable"}
            isAnimationActive={reduced === false} />
          <Line type="linear" dataKey="count" name="Tasks" stroke="var(--chart-accent)" strokeWidth={2.5}
            dot={points.length <= 45 || points.length !== buckets.length ? { r: 3, fill: "var(--surface)" } : false}
            connectNulls={false} isAnimationActive={reduced === false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
    {points.length !== buckets.length && <p className="chart-note">Dates without tasks are omitted in this range.</p>}
    <ChartTable title={title} columns={["UTC date", "Tasks"]}>
      {buckets.map(row => <tr key={row.date}><th scope="row">{row.date}</th><td className="mono">{integer.format(row.count)}</td></tr>)}
    </ChartTable>
  </ChartPanel>;
}
