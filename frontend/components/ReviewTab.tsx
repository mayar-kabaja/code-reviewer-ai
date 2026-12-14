"use client";

import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import type { Issue, ReviewReport } from "@/lib/types";

interface ReviewTabProps {
  report: ReviewReport;
  refactoredCode: string | null | undefined;
  refactorLoading: boolean;
  onRefactor: () => void;
  onCopy: () => void;
  onApply: () => void;
}

const SEVERITIES = ["critical", "high", "medium", "low"] as const;

const CATEGORY_LABELS: Record<string, string> = {
  bug: "Bug",
  bugs: "Bug",
  security: "Security",
  performance: "Performance",
  style: "Style",
};

function scoreClass(score: number) {
  return score >= 80 ? "good" : score >= 60 ? "ok" : "bad";
}

function scoreLabel(score: number) {
  if (score >= 90) return "Excellent";
  if (score >= 80) return "Good";
  if (score >= 60) return "Needs work";
  if (score >= 40) return "Poor";
  return "Critical";
}

function ScoreRing({ score }: { score: number }) {
  const r = 34;
  const circ = 2 * Math.PI * r;
  const cls = scoreClass(score);
  return (
    <div className="rv-ring">
      <svg viewBox="0 0 80 80" width={80} height={80}>
        <circle className="rv-ring-bg" cx={40} cy={40} r={r} />
        <circle
          className={`rv-ring-fg ${cls}`}
          cx={40}
          cy={40}
          r={r}
          strokeDasharray={circ}
          strokeDashoffset={circ - (Math.max(0, Math.min(100, score)) / 100) * circ}
        />
      </svg>
      <span className={`rv-ring-num ${cls}`}>{score}</span>
    </div>
  );
}

function IssueCard({ issue, index }: { issue: Issue; index: number }) {
  const title = issue.title ?? issue.type ?? issue.issue_type ?? issue.vulnerability_type ?? "Issue";
  return (
    <article className={`rv-issue sev-${issue.severity}`}>
      <header className="rv-issue-head">
        <span className="rv-issue-num">{index + 1}</span>
        <h4 className="rv-issue-title">{title}</h4>
        <div className="rv-issue-meta">
          <span className={`sev-tag ${issue.severity}`}>{issue.severity}</span>
          <span className="cat-tag">{CATEGORY_LABELS[issue.category] ?? issue.category}</span>
          {issue.line ? <span className="rv-line">Line {issue.line}</span> : null}
        </div>
      </header>

      {issue.description && <p className="rv-desc">{issue.description}</p>}

      {issue.code_snippet && (
        <div className="rv-code-pair">
          <div className="rv-code-label">Current</div>
          <pre className="rv-code rv-code-bad">{issue.code_snippet}</pre>
        </div>
      )}

      {(issue.suggestion || issue.fix_code) && (
        <div className="rv-fix">
          <div className="rv-code-label rv-fix-label">How to fix</div>
          {issue.suggestion && <p className="rv-fix-text">{issue.suggestion}</p>}
          {issue.fix_code && <pre className="rv-code rv-code-good">{issue.fix_code}</pre>}
        </div>
      )}
    </article>
  );
}

export function ReviewTab({
  report,
  refactoredCode,
  refactorLoading,
  onRefactor,
  onCopy,
  onApply,
}: ReviewTabProps) {
  const issues = report.issues ?? [];
  const summary = report.summary;
  const score = report.health_score ?? 0;
  const lang = report.context?.language;
  const purpose = report.context?.purpose;
  const improved = refactoredCode ?? report.refactored_code ?? null;

  return (
    <div className="scroll rv">
      {/* 1. Verdict */}
      <section className="rv-hero">
        <ScoreRing score={score} />
        <div className="rv-hero-body">
          <div className="rv-hero-top">
            <span className={`rv-grade ${scoreClass(score)}`}>{scoreLabel(score)}</span>
            {lang && <span className="rv-lang">{lang}</span>}
            {purpose && purpose !== "N/A" && <span className="rv-purpose">{purpose}</span>}
          </div>
          {report.verdict && <p className="rv-verdict">{report.verdict}</p>}
          <div className="rv-counts">
            {SEVERITIES.map((s) => (
              <span key={s} className={`rv-count ${s} ${summary?.[s] ? "" : "zero"}`}>
                <strong>{summary?.[s] ?? 0}</strong> {s}
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* 2. Issues */}
      <h3 className="rv-section">
        Issues <span className="rv-section-count">{issues.length}</span>
      </h3>
      {issues.length === 0 ? (
        <div className="rv-clean">No issues found. The code looks clean.</div>
      ) : (
        issues.map((issue, i) => <IssueCard key={i} issue={issue} index={i} />)
      )}

      {/* 3. Improved code */}
      <h3 className="rv-section">Improved code</h3>
      {improved ? (
        <div className="rv-improved">
          <div className="rv-improved-bar">
            <span>All fixes applied</span>
            <div style={{ display: "flex", gap: 8 }}>
              <Button variant="secondary" onClick={onCopy}>Copy</Button>
              <Button variant="primary" onClick={onApply}>Apply to editor</Button>
            </div>
          </div>
          <pre className="rv-improved-code">{improved}</pre>
        </div>
      ) : (
        <EmptyState
          title="No improved version yet"
          description="Generate a version of your code with the fixes applied."
          action={
            <Button variant="primary" onClick={onRefactor} disabled={refactorLoading}>
              {refactorLoading ? "Generating…" : "Generate improved code"}
            </Button>
          }
        />
      )}
    </div>
  );
}
