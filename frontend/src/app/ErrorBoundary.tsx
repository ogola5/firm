import { Component, type ErrorInfo, type ReactNode } from "react";

/** If a screen fails, say so and offer a reload, instead of leaving a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Screen failed", error, info.componentStack);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main role="alert" className="mx-auto grid max-w-lg gap-3 p-8 text-center">
        <h1 className="m-0 text-2xl">Something went wrong on this screen</h1>
        <p className="m-0 text-muted-foreground">Your work saved on this device is kept. Reload to carry on.</p>
        <button type="button" onClick={() => window.location.reload()}
          className="mx-auto min-h-11 rounded-md bg-primary px-5 font-bold text-primary-foreground">Reload</button>
      </main>
    );
  }
}
