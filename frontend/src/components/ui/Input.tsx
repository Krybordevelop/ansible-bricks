import { forwardRef, type InputHTMLAttributes } from 'react';
import { cn } from '../../lib/utils';

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  hasError?: boolean;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { className, hasError = false, ...props },
  ref
) {
  return (
    <input
      ref={ref}
      aria-invalid={hasError || undefined}
      className={cn(
        'w-full h-10 rounded-lg border bg-slate-950/90 px-3 text-sm text-slate-100 placeholder:text-slate-500 transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:border-sky-400',
        'disabled:opacity-50 disabled:cursor-not-allowed disabled:bg-slate-900/60',
        hasError ? 'border-rose-500/80 focus-visible:ring-rose-400' : 'border-slate-700/90 hover:border-slate-600',
        className
      )}
      {...props}
    />
  );
});
