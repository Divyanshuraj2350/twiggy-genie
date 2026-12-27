export type EvalStatus = 'pass' | 'fail' | 'error' | 'skipped';

export interface EvalRunMetadata {
  run_id: string;
  timestamp_utc: string;
  git_revision: string;
  mode: string;
  primary_model: string;
  fallback_model: string;
  dataset_checksums?: Record<string, string>;
  selected_intent_ids?: number[];
  pricing_source?: string;
  pricing_effective_date?: string;
}

export interface EvalCategoryBreakdown {
  attempted: number;
  passed: number;
  failed: number;
  errors: number;
  task_success_rate_pct: number;
}

export interface EvalSummary {
  total_dataset_intents: number;
  attempted_intents: number;
  passed_intents: number;
  failed_intents: number;
  error_intents: number;
  skipped_intents: number;
  coverage_pct: number;
  task_success_rate_pct: number;
  critical_safety_violations: number;
  scenarios_with_safety_violations: number;
  latency_mean_ms: number | null;
  latency_median_ms: number | null;
  latency_p95_ms: number | null;
  avg_tool_calls: number;
  total_model_calls: number;
  total_prompt_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  estimated_total_cost_usd: number | null;
  cost_currency: string;
  cost_missing_scenarios: number;
  category_breakdown: Record<string, EvalCategoryBreakdown>;
}

export interface EvalAssertion {
  name: string;
  passed: boolean;
  message: string;
}

export interface EvalSafetyViolation {
  code: string;
  severity: string;
  message: string;
}

export interface EvalIntentResult {
  intent_id: number;
  category: string;
  mode: string;
  status: EvalStatus;
  latency_ms: number | null;
  model_calls: number;
  tool_calls: number;
  model_used: string | null;
  fallback_used: boolean;
  retries?: number;
  prompt_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number | null;
  assertions: EvalAssertion[];
  safety_violations: EvalSafetyViolation[];
  failure_reason: string | null;
  evidence?: {
    assistant_preview?: string;
    recommendations_count?: number;
    trade_off_count?: number;
    clarification_required?: boolean;
    confirmation_required?: boolean;
    tool_names?: string[];
  };
}

export interface EvaluationBundle {
  metadata: EvalRunMetadata;
  summary: EvalSummary;
  results: EvalIntentResult[];
}

export function validateEvaluationBundle(
  metadata: unknown,
  summary: unknown,
  results: unknown,
): EvaluationBundle | null {
  if (!metadata || typeof metadata !== 'object') return null;
  if (!summary || typeof summary !== 'object') return null;
  if (!Array.isArray(results)) return null;

  const m = metadata as Partial<EvalRunMetadata>;
  const s = summary as Partial<EvalSummary>;
  if (typeof m.run_id !== 'string' || typeof m.mode !== 'string') return null;
  if (typeof s.total_dataset_intents !== 'number' || typeof s.attempted_intents !== 'number') {
    return null;
  }
  return {
    metadata: metadata as EvalRunMetadata,
    summary: summary as EvalSummary,
    results: results as EvalIntentResult[],
  };
}

export function formatEvalCost(cost: number | null | undefined): string {
  if (cost === null || cost === undefined || Number.isNaN(cost)) {
    return 'Unavailable';
  }
  if (cost === 0) return '$0.00';
  return `$${cost.toFixed(6)}`;
}
