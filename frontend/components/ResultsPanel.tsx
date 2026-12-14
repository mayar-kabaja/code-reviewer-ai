"use client";

import { ReviewTab } from "./ReviewTab";
import { EmptyState } from "./ui/EmptyState";
import { LoadingState } from "./ui/LoadingSpinner";
import type { ReviewReport } from "@/lib/types";

interface ResultsPanelProps {
  report: ReviewReport | null;
  refactoredCode: string | null;
  refactorLoading: boolean;
  loading: boolean;
  onRefactor: () => void;
  onCopyRefactored: () => void;
  onApplyRefactored: () => void;
}

export function ResultsPanel({
  report,
  refactoredCode,
  refactorLoading,
  loading,
  onRefactor,
  onCopyRefactored,
  onApplyRefactored,
}: ResultsPanelProps) {
  const issueCount = report?.issues?.length ?? 0;

  return (
    <div className="panel">
      <div className="panelHeader results-header">
        <div className="panelTitle">
          Review
          {report && !loading && issueCount > 0 && (
            <span className="tab-badge" style={{ marginLeft: 0 }}>
              {issueCount} issue{issueCount !== 1 ? "s" : ""}
            </span>
          )}
        </div>
      </div>

      <div className="tab-content active">
        {loading ? (
          <LoadingState text="Reviewing your code…" />
        ) : report ? (
          <ReviewTab
            report={report}
            refactoredCode={refactoredCode}
            refactorLoading={refactorLoading}
            onRefactor={onRefactor}
            onCopy={onCopyRefactored}
            onApply={onApplyRefactored}
          />
        ) : (
          <div className="scroll">
            <EmptyState
              title="Ready to review"
              description='Paste your code on the left and click "Analyze Code". The full review appears here: score, issues with fixes, and improved code.'
            />
          </div>
        )}
      </div>
    </div>
  );
}
