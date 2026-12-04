export type Severity = "critical" | "high" | "medium" | "low" | "info";

export interface Plan {
  slug: string;
  name: string;
  monthly_review_quota: number;
}

export interface User {
  id: string;
  email: string;
  name: string;
  default_model: string | null;
  plan: Plan;
  created_at: string;
}

export interface Session {
  user: User;
  csrf_token: string;
}

export interface Usage {
  plan: Plan;
  period_start: string;
  period_end: string;
  used: number;
  quota: number;
  remaining: number;
  input_tokens: number;
  output_tokens: number;
}

export interface Finding {
  severity: Severity;
  title: string;
  file: string | null;
  line: number | null;
  explanation: string;
  suggested_fix: string | null;
}

export interface ReviewResult {
  summary: string;
  score: number;
  findings: Finding[];
}

export interface ReviewSummary {
  id: string;
  status: "pending" | "completed" | "failed";
  source: "dashboard" | "api";
  language: string;
  filename: string | null;
  provider: string;
  model: string;
  summary: string | null;
  score: number | null;
  findings_count: number;
  created_at: string;
  completed_at: string | null;
}

export interface Review extends ReviewSummary {
  input_text: string;
  result: ReviewResult | null;
  error: string | null;
  input_tokens: number;
  output_tokens: number;
}

export interface ReviewPage {
  items: ReviewSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface Overview {
  usage: Usage;
  recent_reviews: ReviewSummary[];
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface ApiKeyCreated extends ApiKey {
  key: string;
}

export interface ModelsInfo {
  provider: string;
  default_model: string;
  models: string[];
  languages: string[];
}
