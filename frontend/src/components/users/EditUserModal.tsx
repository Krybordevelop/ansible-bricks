import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { usersApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import { EMAIL_REGEX } from '../../lib/utils';
import type { UserResponse, UserRole, UserUpdateRequest } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Select } from '../ui/Select';

interface EditUserModalProps {
  user: UserResponse | null;
  isSelf: boolean;
  onClose: () => void;
  onUpdated: (user: UserResponse) => void;
}

interface FieldErrors {
  email?: string;
  password?: string;
}

export function EditUserModal({ user, isSelf, onClose, onUpdated }: EditUserModalProps) {
  const { t } = useTranslation(['users', 'common', 'errors']);

  const [email, setEmail] = useState('');
  const [role, setRole] = useState<UserRole>('viewer');
  const [isActive, setIsActive] = useState(true);
  const [password, setPassword] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (user) {
      setEmail(user.email);
      setRole(user.role);
      setIsActive(user.is_active);
      setPassword('');
      setFieldErrors({});
      setApiError(null);
      setSubmitting(false);
    }
  }, [user]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!user) {
      return;
    }

    setApiError(null);

    const errors: FieldErrors = {};
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !EMAIL_REGEX.test(trimmedEmail)) {
      errors.email = t('users:validation.emailInvalid');
    }
    if (password.length > 0) {
      if (password.length < 10) {
        errors.password = t('users:validation.passwordMinLength');
      } else if (password.length > 128) {
        errors.password = t('users:validation.passwordMaxLength');
      }
    }

    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);

    const payload: UserUpdateRequest = {
      email: trimmedEmail,
    };

    if (!isSelf) {
      payload.role = role;
      payload.is_active = isActive;
    }

    if (password.length > 0) {
      payload.password = password;
    }

    try {
      const updated = await usersApi.update(user.id, payload);
      onUpdated(updated);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={user !== null}
      onClose={onClose}
      title={t('users:editModal.title')}
      description={user ? t('users:editModal.description', { username: user.username }) : undefined}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="edit-user-form" isLoading={submitting}>
            {submitting ? t('users:editModal.submitting') : t('users:editModal.submit')}
          </Button>
        </>
      }
    >
      <form id="edit-user-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {isSelf && <Alert variant="info">{t('users:editModal.selfProtectionNotice')}</Alert>}
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label htmlFor="edit-user-email" className="block text-sm font-medium text-slate-200">
            {t('users:editModal.emailLabel')}
          </label>
          <Input
            id="edit-user-email"
            name="email"
            type="email"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              if (fieldErrors.email) {
                setFieldErrors((prev) => ({ ...prev, email: undefined }));
              }
            }}
            hasError={Boolean(fieldErrors.email)}
          />
          {fieldErrors.email && (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.email}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label htmlFor="edit-user-role" className="block text-sm font-medium text-slate-200">
            {t('users:editModal.roleLabel')}
          </label>
          <Select
            id="edit-user-role"
            name="role"
            value={role}
            disabled={isSelf}
            onChange={(e) => setRole(e.target.value as UserRole)}
          >
            <option value="viewer">{t('common:roles.viewer')}</option>
            <option value="operator">{t('common:roles.operator')}</option>
            <option value="admin">{t('common:roles.admin')}</option>
          </Select>
        </div>

        <label
          className={`flex items-center gap-2.5 pt-1 text-sm text-slate-200 ${
            isSelf ? 'opacity-60 cursor-not-allowed' : 'cursor-pointer'
          }`}
        >
          <input
            type="checkbox"
            checked={isActive}
            disabled={isSelf}
            onChange={(e) => setIsActive(e.target.checked)}
            className="h-4 w-4 rounded border-slate-600 bg-slate-950 text-sky-500 focus:ring-2 focus:ring-sky-400 focus:ring-offset-0 disabled:cursor-not-allowed"
          />
          <span>{t('users:editModal.activeLabel')}</span>
        </label>

        <div className="space-y-1.5 pt-1">
          <label htmlFor="edit-user-password" className="block text-sm font-medium text-slate-200">
            {t('users:editModal.passwordLabel')}
          </label>
          <Input
            id="edit-user-password"
            name="password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => {
              setPassword(e.target.value);
              if (fieldErrors.password) {
                setFieldErrors((prev) => ({ ...prev, password: undefined }));
              }
            }}
            placeholder={t('users:editModal.passwordPlaceholder')}
            hasError={Boolean(fieldErrors.password)}
            aria-describedby="edit-user-password-hint"
          />
          {fieldErrors.password ? (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.password}
            </p>
          ) : (
            <p id="edit-user-password-hint" className="text-xs text-slate-400">
              {t('users:editModal.passwordHint')}
            </p>
          )}
        </div>
      </form>
    </Modal>
  );
}
