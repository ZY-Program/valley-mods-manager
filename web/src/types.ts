export type ApiResponse<T = unknown> = {
  ok: boolean;
  message?: string;
  error?: string;
} & T;

export type DependencyRef = {
  unique_id: string;
  required: boolean;
  minimum_version: string | null;
  source: string;
};

export type ModNode = {
  unique_id: string;
  name: string;
  version: string;
  manifest_path: string;
  top_dir_actual: string;
  top_dir_key: string;
  top_path: string;
  enabled: boolean;
  has_dll: boolean;
  is_content_pack: boolean;
  content_pack_for: string | null;
  dependencies: DependencyRef[];
  dependents: string[];
  layer: number;
  missing_required: string[];
  missing_optional: string[];
  disabled_required: string[];
  disabled_optional: string[];
  warnings: string[];
};

export type TopDir = {
  key: string;
  actual_name: string;
  path: string;
  enabled: boolean;
  node_ids: string[];
};

export type PackageSummary = {
  top_key: string;
  label: string;
  enabled: boolean;
  node_uids: string[];
  matched_uids: string[];
  representative_uid: string | null;
  type_badges: string[];
  route_badge: string;
  risk_count: number;
  upstream_uids: string[];
  downstream_uids: string[];
  required_issue_refs: string[];
  optional_issue_refs: string[];
};

export type GraphRect = {
  uid: string;
  x: number;
  y: number;
  width: number;
  height: number;
  center_x: number;
  center_y: number;
};

export type RouteEdge = {
  source_uid: string;
  target_uid: string;
  required: boolean;
  kind: string;
};

export type RouteInfo = {
  edges: RouteEdge[];
  labels: Record<string, string>;
  roles: Record<string, string>;
  trunk_uids: string[];
  trunk_roots: string[];
  branch_uids: string[];
  optional_uids: string[];
  orphan_uids: string[];
  risk_uids: string[];
  virtual_uids: string[];
  match_uids: string[];
  groups: Record<string, string[]>;
};

export type Layout = {
  width: number;
  height: number;
  mode: string;
  rects: GraphRect[];
  route: RouteInfo | null;
};

export type Profile = {
  name: string;
  game_path: string;
  mods_path: string;
  enabled_top_dirs: string[];
  disabled_top_dirs: string[];
  created_at: string;
  note: string;
};

export type Summary = {
  manifest_count: number;
  top_dir_count: number;
  parse_error_count: number;
  missing_required_count: number;
  missing_optional_count: number;
  disabled_required_count: number;
  smapi: Record<string, unknown> | null;
  vortex: Record<string, unknown> | null;
};

export type ParseError = {
  path: string;
  message: string;
};

export type AppState = {
  game_path: string;
  mods_path: string;
  status_filters: string[];
  search: string;
  status_filter: string;
  summary: Summary;
  nodes: ModNode[];
  top_dirs: TopDir[];
  packages: PackageSummary[];
  layout: Layout | null;
  profiles: Profile[];
  parse_errors: ParseError[];
};

export type PlanOperation = {
  source: string;
  destination: string;
  top_dir_key: string;
  action: string;
};

export type ActionPlan = {
  id: string;
  title: string;
  summary_lines: string[];
  blocked: boolean;
  warnings: string[];
  affected_top_dirs: string[];
  cascade_top_dirs: string[];
  optional_impacted: string[];
  operations: PlanOperation[];
};

export type ValleyApi = {
  get_initial_state(): Promise<ApiResponse<{ state: AppState }>>;
  scan_game_path(gamePath: string): Promise<ApiResponse<{ state: AppState }>>;
  set_filter(search: string, statusFilter: string): Promise<ApiResponse<{ state: AppState }>>;
  choose_game_directory(): Promise<ApiResponse<{ path: string | null }>>;
  save_profile(name: string): Promise<ApiResponse<{ state: AppState }>>;
  plan_disable_top(topKey: string): Promise<ApiResponse<{ plan: ActionPlan }>>;
  plan_enable_top(topKey: string): Promise<ApiResponse<{ plan: ActionPlan }>>;
  plan_apply_profile(name: string): Promise<ApiResponse<{ plan: ActionPlan }>>;
  apply_plan(planId: string): Promise<ApiResponse<{ state: AppState }>>;
};

declare global {
  interface Window {
    pywebview?: {
      api: ValleyApi;
    };
  }
}
