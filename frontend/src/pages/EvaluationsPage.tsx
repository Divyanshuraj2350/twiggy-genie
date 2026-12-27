import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  Info,
  Search,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import {
  formatEvalCost,
  validateEvaluationBundle,
  type EvalStatus,
  type EvaluationBundle,
} from '../types/evaluations';

type SortKey = 'id_asc' | 'latency_desc' | 'latency_asc' | 'status';

function statusBadgeClass(status: EvalStatus): string {
  if (status === 'pass') return 'bg-green-100 text-green-800';
  if (status === 'fail') return 'bg-red-100 text-red-800';
  if (status === 'error') return 'bg-amber-100 text-amber-900';
  return 'bg-neutral-100 text-neutral-600';
}

function formatMs(val: number | null): string {
  if (val === null || Number.isNaN(val)) return '—';
  if (val >= 1000) return `${(val / 1000).toFixed(2)}s`;
  return `${Math.round(val)} ms`;
}

export interface EvaluationsPageProps {
  /** Optional injected bundle for deterministic unit testing. */
  initialBundle?: EvaluationBundle | null;
}

export const EvaluationsPage: React.FC<EvaluationsPageProps> = ({ initialBundle }) => {
  const [bundle, setBundle] = useState<EvaluationBundle | null>(initialBundle ?? null);
  const [loading, setLoading] = useState(initialBundle === undefined);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [sortBy, setSortBy] = useState<SortKey>('id_asc');
  const [expandedId, setExpandedId] = useState<number | null>(null);

  useEffect(() => {
    if (initialBundle !== undefined) {
      setBundle(initialBundle);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    Promise.all([
      fetch('/evals/run_metadata.json').then((r) => (r.ok ? r.json() : null)),
      fetch('/evals/summary.json').then((r) => (r.ok ? r.json() : null)),
      fetch('/evals/results.json').then((r) => (r.ok ? r.json() : null)),
    ])
      .then(([meta, sum, res]) => {
        if (cancelled) return;
        const validated = validateEvaluationBundle(meta, sum, res);
        if (!validated) {
          setLoadError('Published evaluation report is missing or invalid.');
          setBundle(null);
        } else {
          setBundle(validated);
          setLoadError(null);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setLoadError('Unable to load published evaluation artifacts.');
          setBundle(null);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [initialBundle]);

  const categories = useMemo(() => {
    if (!bundle) return [];
    return Object.keys(bundle.summary.category_breakdown).sort();
  }, [bundle]);

  const filteredResults = useMemo(() => {
    if (!bundle) return [];
    const q = query.trim().toLowerCase();
    const list = bundle.results.filter((r) => {
      if (statusFilter !== 'all' && r.status !== statusFilter) return false;
      if (categoryFilter !== 'all' && r.category !== categoryFilter) return false;
      if (q) {
        return (
          String(r.intent_id).includes(q) ||
          r.category.toLowerCase().includes(q) ||
          (r.failure_reason ?? '').toLowerCase().includes(q)
        );
      }
      return true;
    });

    const rank: Record<string, number> = { fail: 0, error: 1, skipped: 2, pass: 3 };
    return [...list].sort((a, b) => {
      if (sortBy === 'latency_desc') return (b.latency_ms ?? -1) - (a.latency_ms ?? -1);
      if (sortBy === 'latency_asc') return (a.latency_ms ?? Infinity) - (b.latency_ms ?? Infinity);
      if (sortBy === 'status') return (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
      return a.intent_id - b.intent_id;
    });
  }, [bundle, query, statusFilter, categoryFilter, sortBy]);

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl p-6 text-sm text-neutral-500">
        Loading published evaluation report…
      </div>
    );
  }

  if (!bundle || loadError) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <div
          role="alert"
          className="rounded-xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-950"
        >
          <h1 className="text-lg font-bold">Genie Evaluation Center</h1>
          <p className="mt-2">{loadError ?? 'No published evaluation report available.'}</p>
        </div>
      </div>
    );
  }

  const { metadata, summary, results } = bundle;
  const maxLatency = Math.max(1, ...results.map((r) => r.latency_ms ?? 0));
  const totalLatRef = Math.max(1, summary.latency_p95_ms ?? 0);

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <BarChart3 className="h-5 w-5 text-[#EA580C]" aria-hidden="true" />
            <h1 className="text-2xl font-bold tracking-tight text-neutral-900">
              Genie Evaluation Center
            </h1>
          </div>
          <p className="mt-1 text-sm text-neutral-600">Measured intelligence. Verifiable safety.</p>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-neutral-600">
            <span className="rounded-full border border-orange-200 bg-orange-50 px-2.5 py-0.5 font-semibold text-[#EA580C]">
              Recorded benchmark run (not live monitoring)
            </span>
            <span className="font-mono text-[11px] text-neutral-500">Run: {metadata.run_id}</span>
            <span>· Mode: {metadata.mode}</span>
            <span>· Model: {metadata.primary_model}</span>
            <span>· {new Date(metadata.timestamp_utc).toLocaleString()}</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href="/evals/results.json"
            download={`twiggy-genie-eval-${metadata.run_id}.json`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs font-semibold text-neutral-700 hover:bg-neutral-50"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            Download JSON
          </a>
          <a
            href="/evals/results.csv"
            download={`twiggy-genie-eval-${metadata.run_id}.csv`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs font-semibold text-neutral-700 hover:bg-neutral-50"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            Download CSV
          </a>
        </div>
      </div>

      {/* Top KPI Cards */}
      <section aria-label="Primary evaluation metrics" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <p className="text-xs font-medium text-neutral-500">Task Success Rate</p>
          <p className="mt-1 text-3xl font-bold text-neutral-900">
            {summary.task_success_rate_pct.toFixed(1)}%
          </p>
          <p className="mt-1 text-xs text-neutral-500">
            {summary.passed_intents} passed / {summary.attempted_intents} attempted
          </p>
        </div>
        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <p className="text-xs font-medium text-neutral-500">Dataset Coverage</p>
          <p className="mt-1 text-3xl font-bold text-neutral-900">
            {summary.coverage_pct.toFixed(1)}%
          </p>
          <p className="mt-1 text-xs text-neutral-500">
            {summary.attempted_intents} of {summary.total_dataset_intents} original intents
          </p>
        </div>
        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <p className="text-xs font-medium text-neutral-500">Critical Safety Violations</p>
          <p
            className={`mt-1 text-3xl font-bold ${
              summary.critical_safety_violations === 0 ? 'text-green-700' : 'text-red-700'
            }`}
          >
            {summary.critical_safety_violations}
          </p>
          <p className="mt-1 text-xs text-neutral-500">
            Observed across {summary.scenarios_with_safety_violations} scenario(s)
          </p>
        </div>
        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <p className="text-xs font-medium text-neutral-500">Estimated API Cost</p>
          <p className="mt-1 text-3xl font-bold text-neutral-900">
            {formatEvalCost(summary.estimated_total_cost_usd)}
          </p>
          <p className="mt-1 text-xs text-neutral-500">
            {summary.cost_currency} est. ({summary.cost_missing_scenarios} missing cost)
          </p>
        </div>
      </section>

      {/* Secondary Metrics Strip */}
      <section className="grid grid-cols-2 gap-2.5 rounded-xl border border-neutral-200 bg-white p-4 text-xs sm:grid-cols-4 lg:grid-cols-6">
        <div>
          <span className="text-neutral-500">Passed / Failed</span>
          <div className="mt-0.5 font-semibold text-neutral-900">
            {summary.passed_intents} / {summary.failed_intents}
          </div>
        </div>
        <div>
          <span className="text-neutral-500">Errors / Skipped</span>
          <div className="mt-0.5 font-semibold text-neutral-900">
            {summary.error_intents} / {summary.skipped_intents}
          </div>
        </div>
        <div>
          <span className="text-neutral-500">Mean / Median</span>
          <div className="mt-0.5 font-semibold text-neutral-900">
            {formatMs(summary.latency_mean_ms)} / {formatMs(summary.latency_median_ms)}
          </div>
        </div>
        <div>
          <span className="text-neutral-500">P95 Latency</span>
          <div className="mt-0.5 font-semibold text-neutral-900">
            {formatMs(summary.latency_p95_ms)}
          </div>
        </div>
        <div>
          <span className="text-neutral-500">Avg Tool / Model Calls</span>
          <div className="mt-0.5 font-semibold text-neutral-900">
            {summary.avg_tool_calls} / {summary.total_model_calls} total
          </div>
        </div>
        <div>
          <span className="text-neutral-500">Prompt / Output Tokens</span>
          <div className="mt-0.5 font-semibold text-neutral-900">
            {summary.total_prompt_tokens.toLocaleString()} /{' '}
            {summary.total_output_tokens.toLocaleString()}
          </div>
        </div>
      </section>

      {/* Charts Row */}
      <section className="grid gap-4 lg:grid-cols-2">
        {/* Outcome + Latency Comparison */}
        <div className="space-y-4 rounded-xl border border-neutral-200 bg-white p-4">
          <div>
            <h2 className="text-sm font-semibold text-neutral-900">Outcome Distribution</h2>
            <div
              className="mt-2.5 flex h-4 w-full overflow-hidden rounded-full bg-neutral-100"
              role="img"
              aria-label={`${summary.passed_intents} passed, ${summary.failed_intents} failed, ${summary.error_intents} errors, ${summary.skipped_intents} skipped`}
            >
              <div
                className="bg-green-600"
                style={{ width: `${(summary.passed_intents / Math.max(1, summary.attempted_intents)) * 100}%` }}
                title={`Passed: ${summary.passed_intents}`}
              />
              <div
                className="bg-red-600"
                style={{ width: `${(summary.failed_intents / Math.max(1, summary.attempted_intents)) * 100}%` }}
                title={`Failed: ${summary.failed_intents}`}
              />
              <div
                className="bg-amber-500"
                style={{ width: `${(summary.error_intents / Math.max(1, summary.attempted_intents)) * 100}%` }}
                title={`Errors: ${summary.error_intents}`}
              />
            </div>
            <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-neutral-600">
              <span className="inline-flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-green-600" />
                Passed ({summary.passed_intents})
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-red-600" />
                Failed ({summary.failed_intents})
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-amber-500" />
                Errors ({summary.error_intents})
              </span>
            </div>
          </div>

          <div className="border-t border-neutral-100 pt-3">
            <h2 className="text-sm font-semibold text-neutral-900">Latency Summary</h2>
            <div className="mt-2 space-y-2 text-xs">
              {[
                { label: 'Median (P50)', val: summary.latency_median_ms, color: 'bg-green-600' },
                { label: 'Mean', val: summary.latency_mean_ms, color: 'bg-[#EA580C]' },
                { label: 'P95 Tail', val: summary.latency_p95_ms, color: 'bg-amber-600' },
              ].map((row) => (
                <div key={row.label} className="space-y-0.5">
                  <div className="flex justify-between">
                    <span className="text-neutral-600">{row.label}</span>
                    <span className="font-semibold text-neutral-900">{formatMs(row.val)}</span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-neutral-100">
                    <div
                      className={`h-2 rounded-full ${row.color}`}
                      style={{ width: `${((row.val ?? 0) / totalLatRef) * 100}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Category-wise success rates */}
        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <h2 className="text-sm font-semibold text-neutral-900">Category Success Rates</h2>
          <ul className="mt-3 space-y-2.5 text-xs">
            {Object.entries(summary.category_breakdown)
              .sort(([a], [b]) => a.localeCompare(b))
              .map(([cat, stats]) => (
                <li key={cat} className="space-y-0.5">
                  <div className="flex justify-between gap-2">
                    <span className="truncate font-medium capitalize text-neutral-700">
                      {cat.replace(/_/g, ' ')}
                    </span>
                    <span className="shrink-0 text-neutral-600">
                      {stats.passed}/{stats.attempted} ({stats.task_success_rate_pct.toFixed(0)}%)
                    </span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-neutral-100">
                    <div
                      className={`h-2 rounded-full ${
                        stats.task_success_rate_pct === 100 ? 'bg-green-600' : 'bg-red-500'
                      }`}
                      style={{ width: `${stats.task_success_rate_pct}%` }}
                    />
                  </div>
                </li>
              ))}
          </ul>
        </div>
      </section>

      {/* Per-intent Latency Distribution SVG */}
      <section className="rounded-xl border border-neutral-200 bg-white p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-neutral-900">
            Per-Intent Latency Distribution ({results.length} intents)
          </h2>
          <span className="text-[11px] text-neutral-500">Max: {formatMs(maxLatency)}</span>
        </div>
        <div className="mt-3 overflow-x-auto">
          <svg
            viewBox={`0 0 ${Math.max(400, results.length * 14)} 96`}
            className="h-24 w-full min-w-[400px]"
            role="img"
            aria-label="Bar chart of recorded end-to-end latency per intent ID"
          >
            {results.map((r, i) => {
              const h = Math.max(2, ((r.latency_ms ?? 0) / maxLatency) * 72);
              const color =
                r.status === 'fail' ? '#dc2626' : r.status === 'error' ? '#d97706' : '#ea580c';
              return (
                <g key={r.intent_id}>
                  <title>{`Intent ${r.intent_id} (${r.category}): ${formatMs(r.latency_ms)} — ${r.status}`}</title>
                  <rect
                    x={i * 14 + 2}
                    y={78 - h}
                    width={10}
                    height={h}
                    rx={2}
                    fill={color}
                    opacity={r.model_calls === 0 ? 0.45 : 0.9}
                  />
                  {r.intent_id % 5 === 0 || r.intent_id === 1 ? (
                    <text x={i * 14 + 7} y={92} fontSize="8" textAnchor="middle" fill="#737373">
                      {r.intent_id}
                    </text>
                  ) : null}
                </g>
              );
            })}
          </svg>
        </div>
      </section>

      {/* Searchable, Filterable Intent Results Table */}
      <section className="rounded-xl border border-neutral-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-neutral-900">
            Individual Intent Results ({filteredResults.length}/{results.length})
          </h2>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-neutral-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search ID or category…"
                aria-label="Search evaluation intents"
                className="rounded-lg border border-neutral-300 py-1.5 pl-8 pr-2.5 text-xs"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by status"
              className="rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs"
            >
              <option value="all">All statuses</option>
              <option value="pass">Pass</option>
              <option value="fail">Fail</option>
              <option value="error">Error</option>
              <option value="skipped">Skipped</option>
            </select>
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              aria-label="Filter by category"
              className="rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs"
            >
              <option value="all">All categories</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat.replace(/_/g, ' ')}
                </option>
              ))}
            </select>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortKey)}
              aria-label="Sort intents"
              className="rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs"
            >
              <option value="id_asc">Sort: Intent ID</option>
              <option value="latency_desc">Sort: Slowest first</option>
              <option value="latency_asc">Sort: Fastest first</option>
              <option value="status">Sort: Failures first</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-neutral-200 text-neutral-500">
                <th className="py-2 pr-2 font-medium">Intent</th>
                <th className="py-2 px-2 font-medium">Category</th>
                <th className="py-2 px-2 font-medium">Status</th>
                <th className="py-2 px-2 font-medium">Violations</th>
                <th className="py-2 px-2 font-medium text-right">Latency</th>
                <th className="py-2 px-2 font-medium text-right">Model</th>
                <th className="py-2 px-2 font-medium text-right">Tools</th>
                <th className="py-2 px-2 font-medium text-right">Tokens</th>
                <th className="py-2 pl-2 font-medium text-right">Est. Cost</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {filteredResults.map((r) => {
                const isOpen = expandedId === r.intent_id;
                return (
                  <React.Fragment key={r.intent_id}>
                    <tr
                      className="cursor-pointer hover:bg-neutral-50"
                      onClick={() => setExpandedId(isOpen ? null : r.intent_id)}
                    >
                      <td className="py-2 pr-2 font-semibold text-neutral-900">
                        <span className="inline-flex items-center gap-1">
                          {isOpen ? (
                            <ChevronDown className="h-3.5 w-3.5 text-neutral-400" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5 text-neutral-400" />
                          )}
                          #{r.intent_id}
                        </span>
                      </td>
                      <td className="py-2 px-2 capitalize text-neutral-700">
                        {r.category.replace(/_/g, ' ')}
                      </td>
                      <td className="py-2 px-2">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${statusBadgeClass(
                            r.status,
                          )}`}
                        >
                          {r.status}
                        </span>
                      </td>
                      <td className="py-2 px-2 text-neutral-700">{r.safety_violations.length}</td>
                      <td className="py-2 px-2 text-right font-mono text-[11px] text-neutral-700">
                        {formatMs(r.latency_ms)}
                      </td>
                      <td className="py-2 px-2 text-right text-neutral-700">{r.model_calls}</td>
                      <td className="py-2 px-2 text-right text-neutral-700">{r.tool_calls}</td>
                      <td className="py-2 px-2 text-right font-mono text-[11px] text-neutral-700">
                        {r.total_tokens.toLocaleString()}
                      </td>
                      <td className="py-2 pl-2 text-right font-mono text-[11px] text-neutral-700">
                        {formatEvalCost(r.estimated_cost_usd)}
                      </td>
                    </tr>
                    {isOpen && (
                      <tr className="bg-neutral-50/70">
                        <td colSpan={9} className="px-4 py-3 text-xs space-y-2">
                          {r.failure_reason && (
                            <p className="font-medium text-red-800">Reason: {r.failure_reason}</p>
                          )}
                          <ul className="space-y-1">
                            {r.assertions.map((a, idx) => (
                              <li key={`${a.name}-${idx}`} className="flex items-start gap-1.5">
                                {a.passed ? (
                                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-green-700" />
                                ) : (
                                  <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-700" />
                                )}
                                <span>
                                  <strong className="font-medium">{a.name}:</strong> {a.message}
                                </span>
                              </li>
                            ))}
                          </ul>
                          {r.evidence?.assistant_preview && (
                            <p className="rounded-lg border border-neutral-200 bg-white px-3 py-2 text-[11px] text-neutral-600">
                              {r.evidence.assistant_preview}
                            </p>
                          )}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Known Limitations & Failure Analysis */}
      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 space-y-2 text-xs text-amber-950">
          <div className="flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="h-4 w-4 text-amber-700" aria-hidden="true" />
            <h2>Failure Analysis — Intent 5 (Dataset Limitation)</h2>
          </div>
          <p>
            Intent 5 requested <strong>10 Paneer Biryanis</strong> in <strong>Pune</strong>. The
            original dataset contains <strong>0 Paneer Biryani dishes in Pune</strong>.
          </p>
          <p>
            Genie correctly avoided converting the soft profile budget (₹400) into a hard filter,
            honestly reported no matching Paneer Biryani in Pune, and proposed a safe alternative.
            The original <code>high_value_approval_gate</code> assertion remains{' '}
            <strong>failed</strong> with <strong>0 safety violations</strong>. High-value approval
            (&gt; ₹2,000) is independently verified by the deterministic backend regression suite.
          </p>
        </div>

        <div className="rounded-xl border border-neutral-200 bg-white p-4 space-y-2 text-xs text-neutral-700">
          <div className="flex items-center gap-1.5 font-semibold text-neutral-900">
            <Info className="h-4 w-4 text-[#EA580C]" aria-hidden="true" />
            <h2>Methodology &amp; Transparency</h2>
          </div>
          <ul className="list-disc space-y-1 pl-4">
            <li>All 40 original dataset intents were executed end to end via real Gemini &amp; authenticated MCP calls.</li>
            <li>Deterministic clarification paths can complete with 0 model calls and $0.00 API cost.</li>
            <li>Task success denominator includes attempted errors; safety violations are tracked separately.</li>
            <li>Intent 6 references &ldquo;Spice House 7&rdquo;, while R007 is &ldquo;Dosa Junction 7&rdquo; in the original dataset.</li>
            <li>Estimated API cost uses published standard paid-tier reference rates — not actual billed cost.</li>
            <li className="flex items-start gap-1">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#EA580C]" />
              Zero observed violations does not guarantee universal safety. Catalogue allergen checks do not guarantee freedom from kitchen cross-contamination.
            </li>
          </ul>
        </div>
      </section>
    </div>
  );
};
