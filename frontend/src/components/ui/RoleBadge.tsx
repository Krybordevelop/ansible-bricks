import { useTranslation } from 'react-i18next';
import type { UserRole } from '../../types/api';
import { Badge, type BadgeVariant } from './Badge';

const ROLE_VARIANT: Record<UserRole, BadgeVariant> = {
  admin: 'purple',
  operator: 'primary',
  viewer: 'default',
};

interface RoleBadgeProps {
  role: UserRole;
  className?: string;
}

export function RoleBadge({ role, className }: RoleBadgeProps) {
  const { t } = useTranslation('common');
  return (
    <Badge variant={ROLE_VARIANT[role]} className={className}>
      {t(`roles.${role}`)}
    </Badge>
  );
}
