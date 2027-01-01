import type { HTMLAttributes } from 'react';
import { cn } from '../../lib/utils';

export type BadgeVariant =
  | 'default'
  | 'primary'
  | 'success'
  | 'warning'
  | 'danger'
  | 'purple'
  | 'outline';

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
}

const variantClasses: Record<BadgeVariant, string> = {
  default: 'border-slate-700 bg-slate-800/80 text-slate-200',
  primary: 'border-sky-500/40 bg-sky-500/15 text-sky-300',
  success: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
  warning: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
  danger: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
  purple: 'border-violet-500/40 bg-violet-500/15 text-violet-300',
  outline: 'border-slate-700 bg-transparent text-slate-300',
};

export function Badge({ className, variant = 'default', ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium leading-5 whitespace-nowrap',
        variantClasses[variant],
        className
      )}
      {...props}
    />
  );
}
