export type RunStatus =
  | 'RUNNING'
  | 'FIX_LOOP'
  | 'NEEDS_HUMAN'
  | 'PR_READY'
  | 'MERGED'
  | 'FAILED'
  | 'ABORTED';

export interface RunSummary {
  id: string;
  task_id: string;
  task_description: string;
  branch_name: string;
  scope: string;
  status: RunStatus;
  current_phase: string | null;
  iteration: number;
  max_iterations: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  total_tokens: number;
  pr_title: string | null;
  pr_body: string | null;
  pr_url: string | null;
  escalation_reason: string | null;
  conversation_id: string | null;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  gate_summary: Record<string, string>;
  contract?: Record<string, unknown> | null;
}

export interface StageRecord {
  id: number;
  run_id: string;
  phase_name: string;
  stage_name: string;
  iteration: number;
  status: string;
  agent_role: string | null;
  agent_conversation_id: string | null;
  output: Record<string, unknown> | null;
  summary: string | null;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  total_tokens: number;
  started_at: string;
  finished_at: string | null;
}

export interface GateBlocker {
  id: string;
  file: string;
  line?: number;
  title: string;
  details: string;
  owner: string;
}

export interface GateWarning {
  file: string;
  line?: number;
  message: string;
}

export interface GateVerdict {
  id: number;
  run_id: string;
  iteration: number;
  gate_name: string;
  status: 'PASS' | 'FAIL' | 'SKIPPED';
  summary: string;
  blockers: GateBlocker[];
  warnings: GateWarning[];
  artifacts: string[];
  created_at: string;
}

export interface ArtifactRecord {
  id: number;
  run_id: string;
  gate_name: string | null;
  kind: string;
  label: string;
  rel_path: string;
  mime_type: string;
  size_bytes: number;
  created_at: string;
}

export interface ApprovalRecord {
  id: number;
  run_id: string;
  action: string;
  actor: string;
  guidance: string | null;
  previous_status: string | null;
  new_status: string | null;
  created_at: string;
}

export interface RunDetail extends RunSummary {
  stages: StageRecord[];
  gate_verdicts: GateVerdict[];
  latest_verdicts: Record<string, GateVerdict>;
  artifacts: ArtifactRecord[];
  approvals: ApprovalRecord[];
}

export interface EventItem {
  id: number;
  run_id: string | null;
  conversation_id: string | null;
  source: string;
  event_type: string;
  level: 'debug' | 'info' | 'warn' | 'error';
  tool_name: string | null;
  message: string;
  payload: Record<string, unknown> | null;
  created_at: string;
}

export interface RunsResponse {
  runs: RunSummary[];
  counts: Record<string, number>;
  total: number;
}

export interface HealthResponse {
  status: string;
  service: string;
  db_path: string;
  runs_total: number;
  needs_human_count: number;
  timestamp: string;
}

export interface ProcessItem {
  pid: number;
  ppid: number;
  name: string;
  status: string;
  category: 'conveyor' | 'agent' | 'browser' | 'build_test' | 'ansible' | 'git' | 'other';
  cpu_percent: number;
  memory_mb: number;
  memory_percent: number;
  uptime_seconds: number;
  cwd: string;
  cmdline: string;
  in_repo: boolean;
}

export interface ActiveRunBrief {
  id: string;
  task_id: string;
  branch_name: string;
  scope: string;
  status: RunStatus;
  current_phase: string | null;
  iteration: number;
  max_iterations: number;
  total_tokens: number;
  created_at: string;
  updated_at: string;
}

export interface ActiveStageBrief {
  id: number;
  run_id: string;
  task_id: string;
  phase_name: string;
  stage_name: string;
  iteration: number;
  status: string;
  agent_role: string | null;
  total_tokens: number;
  started_at: string;
  finished_at: string | null;
}

export interface ProcessSnapshot {
  timestamp: string;
  scope: 'workspace' | 'all';
  repo_root: string;
  host: {
    cpu_percent: number;
    cpu_count: number;
    memory_used_mb: number;
    memory_total_mb: number;
    memory_percent: number;
    load_avg: number[];
  };
  summary: {
    process_count: number;
    in_repo_count: number;
    active_runs_count: number;
    active_stages_count: number;
    categories: Record<string, number>;
  };
  conveyor: {
    active_runs: ActiveRunBrief[];
    active_stages: ActiveStageBrief[];
    recent_activity: Array<{
      id: number;
      run_id: string | null;
      source: string;
      event_type: string;
      level: string;
      tool_name: string | null;
      message: string;
      created_at: string;
    }>;
  };
  processes: ProcessItem[];
}
