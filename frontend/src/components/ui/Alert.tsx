import type { HTMLAttributes, ReactNode } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from 'lucide-react';
import { cn } from '../../lib/utils';

export type AlertVariant = 'info' | 'success' | 'warning' | 'danger';

export interface AlertProps extends Omit<HTMLAttributes<HTMLDivElement>, 'title'> {
  variant?: AlertVariant;
  title?: ReactNode;
  children: ReactNode;
}

const variantClasses: Record<AlertVariant, string> = {
  info: 'border-sky-500/35 bg-sky-500/10 text-sky-100',
  success: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-100',
  warning: 'border-amber-500/40 bg-amber-500/10 text-amber-100',
  danger: 'border-rose-500/40 bg-rose-500/10 text-rose-100',
};

const iconColorClasses: Record<AlertVariant, string> = {
  info: 'text-sky-400',
  success: 'text-emerald-400',
  warning: 'text-amber-400',
  danger: 'text-rose-400',
};

function AlertIcon({ variant }: { variant: AlertVariant }) {
  const cls = cn('h-4 w-4 shrink-0 mt-0.5', iconColorClasses[variant]);
  switch (variant) {
    case 'success':
      return <CheckCircle2 className={cls} aria-hidden="true" />;
    case 'warning':
      return <AlertTriangle className={cls} aria-hidden="true" />;
    case 'danger':
      return <AlertCircle className={cls} aria-hidden="true" />;
    case 'info':
    default:
      return <Info className={cls} aria-hidden="true" />;
  }
}

export function Alert({ variant = 'info', title, children, className, role, ...props }: AlertProps) {
  const computedRole = role ?? (variant === 'danger' || variant === 'warning' ? 'alert' : 'status');

  return (
    <div
      role={computedRole}
      className={cn(
        'flex items-start gap-3 rounded-xl border px-4 py-3 text-sm leading-relaxed',
        variantClasses[variant],
        className
      )}
      {...props}
    >
      <AlertIcon variant={variant} />
      <div className="min-w-0 flex-1 space-y-0.5">
        {title && <p className="font-semibold">{title}</p>}
        <div className="text-current/90">{children}</div>
      </div>
    </div>
  );
}
