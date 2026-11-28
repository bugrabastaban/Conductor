import type { Trace } from "../api/client";
import type { RecordedEvent } from "../run/trace";

export function traceRows(events: RecordedEvent[], status: Trace["status"] | "", agent: string, expanded: Map<string, boolean>) {
  const byId = new Map(events.map(event => [event.trace.id, event]));
  const matches = new Set<string>();
  const visible = new Set<string>();
  const filtered = !!(status || agent);
  for (const { trace } of events) {
    if (status && status !== trace.status || agent && agent !== trace.agent) continue;
    matches.add(trace.id);
    let node: Trace | undefined = trace;
    while (node && !visible.has(node.id)) {
      visible.add(node.id);
      node = node.parent_id ? byId.get(node.parent_id)?.trace : undefined;
    }
  }
  const levels = new Map<string | null, RecordedEvent[]>();
  for (const event of events) {
    const { id, parent_id: parent } = event.trace;
    if (!visible.has(id)) continue;
    const key = parent && visible.has(parent) ? parent : null;
    const branch = levels.get(key);
    if (branch) branch.push(event);
    else levels.set(key, [event]);
  }
  const result: { event: RecordedEvent; depth: number; hasChildren: boolean; open: boolean; context: boolean }[] = [];
  function traverse(parent: string | null, depth: number) {
    for (const event of levels.get(parent) ?? []) {
      const id = event.trace.id;
      const hasChildren = levels.has(id);
      const open = hasChildren && (expanded.get(id) ?? (filtered || depth === 0));
      result.push({ event, depth, hasChildren, open, context: !matches.has(id) });
      if (open) traverse(id, depth + 1);
    }
  }
  traverse(null, 0);
  return result;
}
