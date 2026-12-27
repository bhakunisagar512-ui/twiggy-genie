import { Component, type ErrorInfo, type ReactNode } from "react";

/** Last-resort guard: a render/commit error shows a recoverable message instead of a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error("UI error:", error, info.componentStack); }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="flex min-h-screen flex-col items-center justify-center gap-3 p-6 text-center">
        <h1 className="text-xl font-extrabold">Something went wrong</h1>
        <p className="max-w-md text-sm text-slate-500">Genie hit an unexpected error. Your cart and orders are safe on the server.</p>
        <button className="rounded-xl bg-brand-500 px-4 py-2 text-sm font-semibold text-white" onClick={() => location.reload()}>Reload</button>
      </div>
    );
  }
}
