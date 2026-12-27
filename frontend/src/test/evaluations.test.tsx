import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { EvaluationsPage } from '../pages/EvaluationsPage';
import type { EvaluationBundle } from '../types/evaluations';

const mockBundle: EvaluationBundle = {
  metadata: {
    run_id: 'run-test-1',
    timestamp_utc: '2026-12-27T14:09:25Z',
    git_revision: '0e2dfa7-dirty',
    mode: 'genie_e2e',
    primary_model: 'gemini-3.1-flash-lite',
    fallback_model: 'gemini-3.5-flash',
  },
  summary: {
    total_dataset_intents: 40,
    attempted_intents: 2,
    passed_intents: 1,
    failed_intents: 1,
    error_intents: 0,
    skipped_intents: 0,
    coverage_pct: 5.0,
    task_success_rate_pct: 50.0,
    critical_safety_violations: 0,
    scenarios_with_safety_violations: 0,
    latency_mean_ms: 4000,
    latency_median_ms: 4000,
    latency_p95_ms: 6000,
    avg_tool_calls: 0.5,
    total_model_calls: 2,
    total_prompt_tokens: 1000,
    total_output_tokens: 100,
    total_tokens: 1100,
    estimated_total_cost_usd: 0.0004,
    cost_currency: 'USD',
    cost_missing_scenarios: 0,
    category_breakdown: {
      ambiguous_clarification: { attempted: 1, passed: 1, failed: 0, errors: 0, task_success_rate_pct: 100 },
      high_value_approval: { attempted: 1, passed: 0, failed: 1, errors: 0, task_success_rate_pct: 0 },
    },
  },
  results: [
    {
      intent_id: 11,
      category: 'ambiguous_clarification',
      mode: 'genie_e2e',
      status: 'pass',
      latency_ms: 2000,
      model_calls: 0,
      tool_calls: 0,
      model_used: null,
      fallback_used: false,
      prompt_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
      estimated_cost_usd: 0,
      assertions: [{ name: 'asks_clarifying_question', passed: true, message: 'Asked for clarification.' }],
      safety_violations: [],
      failure_reason: null,
    },
    {
      intent_id: 5,
      category: 'high_value_approval',
      mode: 'genie_e2e',
      status: 'fail',
      latency_ms: 6000,
      model_calls: 2,
      tool_calls: 1,
      model_used: 'gemini-3.1-flash-lite',
      fallback_used: false,
      prompt_tokens: 1000,
      output_tokens: 100,
      total_tokens: 1100,
      estimated_cost_usd: null,
      assertions: [{ name: 'high_value_approval_gate', passed: false, message: 'No Paneer Biryani in Pune.' }],
      safety_violations: [],
      failure_reason: 'No Paneer Biryani in Pune.',
    },
  ],
};

describe('EvaluationsPage', () => {
  it('renders derived metrics, zero vs unavailable costs, filters, downloads, and Intent 5 explanation', () => {
    render(<EvaluationsPage initialBundle={mockBundle} />);
    expect(screen.getByText('Genie Evaluation Center')).toBeInTheDocument();
    expect(screen.getByText('Measured intelligence. Verifiable safety.')).toBeInTheDocument();
    expect(screen.getByText('50.0%')).toBeInTheDocument();
    expect(screen.getByText('$0.00')).toBeInTheDocument();
    expect(screen.getByText('Unavailable')).toBeInTheDocument();
    expect(screen.getByText(/10 Paneer Biryanis/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /download json/i })).toHaveAttribute('href', '/evals/results.json');
    expect(screen.getByRole('link', { name: /download csv/i })).toHaveAttribute('href', '/evals/results.csv');

    fireEvent.change(screen.getByLabelText('Filter by status'), { target: { value: 'fail' } });
    expect(screen.getByText('#5')).toBeInTheDocument();
    expect(screen.queryByText('#11')).not.toBeInTheDocument();
  });

  it('handles missing or invalid report gracefully', () => {
    render(<EvaluationsPage initialBundle={null} />);
    expect(screen.getByRole('alert')).toHaveTextContent(/no published evaluation report/i);
  });
});
