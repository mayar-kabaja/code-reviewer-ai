export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type Category = "bug" | "bugs" | "security" | "performance" | "style";

export interface Issue {
  severity: Severity;
  category: Category;
  title?: string;
  type?: string;
  issue_type?: string;
  vulnerability_type?: string;
  line?: number;
  description: string;
  impact?: string;
  suggestion: string;
  code_snippet?: string | null;
  fix_code?: string | null;
}

export interface ReportContext {
  language?: string;
  framework?: string;
  purpose?: string;
}

export interface ReportSummary {
  critical: number;
  high: number;
  medium: number;
  low: number;
  by_category: {
    bugs: number;
    security: number;
    performance: number;
    style: number;
  };
}

export interface ReviewReport {
  health_score: number;
  verdict?: string;
  summary: ReportSummary;
  context: ReportContext;
  issues: Issue[];
  refactored_code?: string | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "agent";
  content: string;
}
