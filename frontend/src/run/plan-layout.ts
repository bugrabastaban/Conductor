import { MarkerType, type Edge } from "@xyflow/react";
import type { Subtask, Task } from "../api/client";

export type DependencyEdge = Edge<{ trackY: number }>;

export function planLayout(plan: NonNullable<Task["plan"]>) {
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
  const positions = [...lanes].flatMap(([depth, lane]) => lane.map((step, index) =>
    ({ step, position: { x: depth * 272, y: (index - (lane.length - 1) / 2) * 176 } })));
  const top = Math.min(0, ...positions.map(({ position }) => position.y));
  const edges: DependencyEdge[] = plan.subtasks.flatMap(step => [...new Set(step.depends_on)].map((source, index) => {
    const skipsLevel = level(step.id) - level(source) > 1;
    return {
      id: source + "-" + step.id, source, target: step.id,
      type: skipsLevel ? "cross-level" : "smoothstep",
      data: skipsLevel ? { trackY: top - 34 - (index % 3) * 14 } : undefined,
      markerEnd: { type: MarkerType.ArrowClosed, color: "var(--line-strong)" },
    };
  }));
  return {
    positions,
    edges,
    topology: JSON.stringify(plan.subtasks.map(step => [step.id, step.depends_on])),
  };
}
