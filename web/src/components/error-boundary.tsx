import { Component } from 'react';
import { PanelFallback } from '@/components/panel-fallback';
import { report } from '@/lib/report';
import type { ErrorInfo, ReactNode } from 'react';

type ErrorBoundaryProps = {
    // Names the part of the page in the fallback ("Fig 3").
    name: string;
    children: ReactNode;
};

type ErrorBoundaryState = {
    failed: boolean;
};

// React only supports error boundaries as class components. One wraps
// the whole app in main.tsx; each figure has its own, so a bad payload
// in one panel never takes the live stream down with it.
export class ErrorBoundary extends Component<
    ErrorBoundaryProps,
    ErrorBoundaryState
> {
    state: ErrorBoundaryState = { failed: false };

    static getDerivedStateFromError(): ErrorBoundaryState {
        return { failed: true };
    }

    componentDidCatch(error: Error, info: ErrorInfo) {
        report(error, {
            boundary: this.props.name,
            componentStack: info.componentStack ?? '',
        });
    }

    render() {
        if (this.state.failed) return <PanelFallback name={this.props.name} />;
        return this.props.children;
    }
}
