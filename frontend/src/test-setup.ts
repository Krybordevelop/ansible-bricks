import '@testing-library/jest-dom/vitest';

if (typeof window !== 'undefined' && typeof window.ResizeObserver === 'undefined') {
  class MockResizeObserver implements ResizeObserver {
    observe(): void {
      // no-op for jsdom
    }

    unobserve(): void {
      // no-op for jsdom
    }

    disconnect(): void {
      // no-op for jsdom
    }
  }

  window.ResizeObserver = MockResizeObserver;
  globalThis.ResizeObserver = MockResizeObserver;
}
