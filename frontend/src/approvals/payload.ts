import type { Approval, JsonValue } from "../api/client";

export const approvalTitles: Record<Approval["trigger"], string> = {
  low_plan_confidence: "Low plan confidence",
  sensitive_tool: "Sensitive action",
  repeated_subtask_failure: "Repeated subtask failure",
  low_review_score: "Low review score",
  budget_exceeded: "Budget notification",
};

export const decisionEffects: Record<Approval["trigger"], readonly [string, string, string]> = {
  low_plan_confidence: ["Run the proposed plan.", "Run the replacement plan.", "Reject this task."],
  sensitive_tool: ["Run the proposed action with the listed arguments.",
    "Run the proposed action with the replacement arguments.", "Skip this sensitive action."],
  repeated_subtask_failure: ["Grant one additional execution attempt.",
    "Retry once with the new subtask description.", "Fail the subtask and task."],
  low_review_score: ["Accept the existing output with a warning.",
    "Replace the output with your text.", "Fail the subtask and task."],
  budget_exceeded: ["", "", ""],
};

export function isObject(value: unknown): value is Record<string, JsonValue> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function initialPayload(approval: Approval): JsonValue {
  if (approval.trigger === "sensitive_tool" && isObject(approval.proposed_action)) {
    return approval.proposed_action.arguments ?? null;
  }
  if (approval.trigger === "repeated_subtask_failure" && isObject(approval.context.step)) {
    const subtask = approval.context.step.subtask;
    if (isObject(subtask) && typeof subtask.description === "string") return subtask.description;
    return "";
  }
  return approval.proposed_action;
}

const planKeys = ["goal", "confidence", "subtasks"];
const stepKeys = ["id", "description", "specialist", "depends_on", "inputs", "expected_output", "complexity"];
const emailKeys = ["to", "subject", "body"];
const hasKeys = (value: Record<string, JsonValue>, keys: string[]) =>
  Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
const nonblank = (value: unknown): value is string => typeof value === "string" && !!value.trim();
const strings = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every(item => typeof item === "string");
const stepId = (value: unknown): value is string => typeof value === "string" && /^s[0-9]+$/.test(value);
const bytes = (value: string) => new TextEncoder().encode(value).byteLength;

function planProblem(value: JsonValue) {
  if (!isObject(value) || !hasKeys(value, planKeys) || !nonblank(value.goal) ||
      typeof value.confidence !== "number" || !Number.isFinite(value.confidence) ||
      value.confidence < 0 || value.confidence > 1 ||
      !Array.isArray(value.subtasks) || value.subtasks.length < 1 || value.subtasks.length > 8) {
    return "Use a plan object with a goal, confidence from 0 to 1, and one to eight subtasks.";
  }
  const steps = new Map<string, { dependencies: string[]; specialist: string }>();
  for (const step of value.subtasks) {
    if (!isObject(step) || !hasKeys(step, stepKeys) || !stepId(step.id) ||
        !nonblank(step.description) || !nonblank(step.expected_output) ||
        typeof step.specialist !== "string" || !["researcher", "analyst", "writer"].includes(step.specialist) ||
        typeof step.complexity !== "string" || !["low", "medium", "high"].includes(step.complexity) ||
        !strings(step.inputs) || !strings(step.depends_on) || !step.depends_on.every(stepId)) {
      return "Each subtask needs a valid ID, description, specialist, dependencies, inputs, expected output, and complexity.";
    }
    if (steps.has(step.id)) return "Subtask IDs must be unique.";
    steps.set(step.id, { dependencies: step.depends_on, specialist: step.specialist });
  }
  const visited = new Set<string>();
  const frontier = new Set<string>();
  const used = new Set<string>();
  function visit(id: string): boolean {
    if (visited.has(id)) return true;
    const step = steps.get(id);
    if (!step || frontier.has(id)) return false;
    frontier.add(id);
    for (const dep of step.dependencies) {
      if (!visit(dep)) return false;
      used.add(dep);
    }
    frontier.delete(id);
    visited.add(id);
    return true;
  }
  if (![...steps.keys()].every(visit)) return "Use existing dependency IDs and remove cycles.";
  const terminal = [...steps].filter(([id]) => !used.has(id));
  if (terminal.length !== 1 || terminal[0]?.[1].specialist !== "writer") {
    return "The plan needs exactly one terminal subtask assigned to the Writer.";
  }
}

type PayloadResult = { payload: JsonValue; error?: never } | { payload?: never; error: string };

export function parseModification(approval: Approval, text: string): PayloadResult {
  let value: JsonValue;
  try { value = JSON.parse(text) as JsonValue; }
  catch { return { error: "Enter valid JSON. Put text values inside double quotes." }; }
  const trigger = approval.trigger;
  if (trigger === "low_plan_confidence") {
    const error = planProblem(value);
    return error ? { error } : { payload: value };
  }
  if (trigger === "sensitive_tool") {
    if (!isObject(approval.proposed_action) || approval.proposed_action.tool !== "send_email") {
      return { error: "This tool’s arguments cannot be edited here." };
    }
    if (!isObject(value) || !hasKeys(value, emailKeys) ||
        !nonblank(value.to) || typeof value.subject !== "string" || typeof value.body !== "string") {
      return { error: "Use an object with exactly three string fields: to, subject, and body. The recipient is required." };
    }
    if ([...value.to].length > 320 || [...value.subject].length > 998 ||
        bytes(JSON.stringify(value)) + 5 > 100_000) {
      return { error: "Shorten the recipient, subject, or body to fit the email size limits." };
    }
    return { payload: value };
  }
  if (trigger === "repeated_subtask_failure" || trigger === "low_review_score") {
    if (!nonblank(value)) return { error: "Enter a nonempty JSON string." };
    const limit = trigger === "repeated_subtask_failure" ? 2_000 : 100_000;
    return bytes(value) > limit
      ? { error: "Shorten the replacement to " + limit.toLocaleString("en") + " UTF-8 bytes or fewer." }
      : { payload: value };
  }
  return { error: "This notification requires no decision." };
}

export const jsonText = (value: JsonValue) => JSON.stringify(value, null, 2);
