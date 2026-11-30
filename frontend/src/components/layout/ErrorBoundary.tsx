import { Component, type ErrorInfo, type ReactNode } from "react";
import { RotateCcw, ShieldAlert } from "lucide-react";
import { clearStoredSessionCache } from "../../hooks/useCareSession";

export interface ErrorBoundaryProps {
  children: ReactNode;
  onResetSession?: () => void;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

/**
 * Global React ErrorBoundary with a 1-click Reset Session recovery path so the
 * app can never white-screen during live demos or senior usage.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = {
    hasError: false,
    errorMessage: "",
  };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error.message || "Unexpected rendering error.",
    };
  }

  componentDidCatch(_error: Error, _errorInfo: ErrorInfo): void {
    // Error details are captured cleanly in boundary state for recovery UI.
  }

  private handleResetSession = (): void => {
    clearStoredSessionCache();
    this.props.onResetSession?.();
    this.setState({ hasError: false, errorMessage: "" });
  };

  render(): ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <div
        role="alert"
        className="flex min-h-screen items-center justify-center bg-slate-100 p-4 text-slate-950"
      >
        <div className="w-full max-w-lg rounded-2xl border-2 border-rose-700 bg-white p-6 shadow-lg sm:p-8">
          <div className="flex items-center gap-3 text-rose-700">
            <ShieldAlert className="h-8 w-8 shrink-0" aria-hidden="true" />
            <h1 className="text-2xl font-bold">Session Needs a Quick Reset</h1>
          </div>

          <p className="mt-4 text-xl leading-relaxed text-slate-900">
            Screen mein temporary dikkat aayi hai. Neeche{" "}
            <strong className="font-semibold">Reset Session</strong> dabayein.
          </p>

          <p className="mt-3 rounded-xl bg-rose-50 px-4 py-3 text-sm font-medium text-rose-900">
            {this.state.errorMessage}
          </p>

          <button
            type="button"
            onClick={this.handleResetSession}
            className="mt-6 inline-flex min-h-[64px] w-full items-center justify-center gap-3 rounded-xl bg-emerald-700 px-6 py-4 text-xl font-bold text-white shadow-sm transition hover:bg-emerald-800"
          >
            <RotateCcw className="h-6 w-6 shrink-0" aria-hidden="true" />
            <span>Reset Session</span>
          </button>
        </div>
      </div>
    );
  }
}
