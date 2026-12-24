export type SourceAttempt = { source: string; status: string; error?: string; issues?: string[] };
export type HistoryQuality = {
  status: "pass" | "degraded" | "unavailable";
  issues: string[];
  coverage: number | null;
  expected_sessions: number;
  complete_valid_sessions: number;
  missing_sessions: string[];
  conflicting_duplicate_dates: string[];
  invalid_ohlc_dates: string[];
  excluded_incomplete_dates: string[];
  exact_duplicate_count: number;
  stale_sessions: number;
  tail_contiguous_sessions: number;
  ma120_sufficient: boolean;
  last_complete_trade_date: string | null;
  expected_trade_date: string | null;
  calendar: { package_version: string; official_verified_years?: number[]; mapping_note: string };
};
export type HistoryProvenance = {
  dataset_id: string;
  batch_id?: string;
  data_hash: string;
  computed_at: string;
  first_seen_at: string;
  quality_version: string;
  config_hash: string;
  persistence_status: string;
  requested_range: { start: string; end: string };
  params: Record<string, unknown>;
  source_refs: Array<{ source: string; provider_symbol: string; price_basis: string; volume_semantics: string; fetched_at: string }>;
};
export type QualityResult = {
  instrument: { symbol: string; name: string };
  quality: HistoryQuality;
  provenance: HistoryProvenance;
  attempts: SourceAttempt[];
  cross_source: { status: string; reason?: string };
  cached: boolean;
  archive_view?: boolean;
  archive_note?: string;
  failure?: boolean;
};
export type HistoryCapabilities = {
  enabled: boolean;
  config_status: string;
  persistence?: { enabled: boolean; status: string };
  analysis?: { enabled: boolean; config_status: string; persistence?: string; breadth_status?: string;
    breadth_availability?: { calculation_implemented: boolean; production_collection_connected: boolean;
      source_validation: string; can_run: boolean; coverage_pct: number | null; message: string; requirements: string[] } };
};

export type AnalysisMetric = { value: number | null; unit: string; available: boolean; formula: string; required_sessions: number; contiguous_valid_sessions: number; window_start?: string; provisional_seed?: boolean };
export type AnalysisDimension = {
  score: number | null; state?: string; status: string; reasons: string[]; notice?: string;
  formula?: string; algorithm_version?: string; metrics?: Record<string, AnalysisMetric>;
  components?: Array<{ name: string; weight: number; normalized: number; contribution_points: number; formula: string; terms: Record<string, number> }>;
  macd_observations?: { histogram_changes?: Array<{ trade_date: string; delta: number | null }>; histogram_change_direction?: string; same_direction_sessions?: number; magnitude_direction?: string; negative_bar_narrowing?: boolean; note?: string };
};
export type MarketAnalysis = {
  analysis_id: string | null; status: string; persistence_status: string; cached?: boolean; cache_origin?: string;
  is_current_target?: boolean; archive_view?: boolean; archive_note?: string;
  trend: AnalysisDimension; risk: AnalysisDimension; breadth: AnalysisDimension;
  metadata: { input_batch_id: string | null; as_of_trade_date: string; computed_at: string; input_hash: string; config_hash: string; quality_version: string;
    source_refs: Array<{ source: string; fetched_at: string; price_basis: string }>;
    params: Record<string, unknown>; algorithm_manifest: Record<string, unknown>; quality: { status: string } };
};
export type AnalysisRun = { run_id: string; status: string; stage: string; completed: number; total: number; analysis_id?: string | null; snapshot?: MarketAnalysis; error?: { code: string; message: string; attempts?: Array<{ source?: string; status?: string }> } };
