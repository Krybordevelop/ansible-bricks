import { forwardRef, type SelectHTMLAttributes } from 'react';
import { cn } from '../../lib/utils';

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean;
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(function Select(
  { className, hasError = false, children, ...props },
  ref
) {
  return (
    <select
      ref={ref}
      aria-invalid={hasError || undefined}
      className={cn(
        'w-full h-10 rounded-lg border bg-slate-950/90 px-3 text-sm text-slate-100 transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:border-sky-400',
        'disabled:opacity-50 disabled:cursor-not-allowed disabled:bg-slate-900/60',
        hasError ? 'border-rose-500/80 focus-visible:ring-rose-400' : 'border-slate-700/90 hover:border-slate-600',
        className
      )}
      {...props}
    >
      {children}
    </select>
  );
});
