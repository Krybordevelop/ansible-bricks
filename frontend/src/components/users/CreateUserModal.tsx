import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { usersApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import { EMAIL_REGEX, USERNAME_REGEX } from '../../lib/utils';
import type { UserResponse, UserRole } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Select } from '../ui/Select';

interface CreateUserModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (user: UserResponse) => void;
}

interface FieldErrors {
  username?: string;
  email?: string;
  password?: string;
}

export function CreateUserModal({ open, onClose, onCreated }: CreateUserModalProps) {
  const { t } = useTranslation(['users', 'common', 'errors']);

  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<UserRole>('viewer');
  const [isActive, setIsActive] = useState(true);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setUsername('');
      setEmail('');
      setPassword('');
      setRole('viewer');
      setIsActive(true);
      setFieldErrors({});
      setApiError(null);
      setSubmitting(false);
    }
  }, [open]);

  const validate = (): FieldErrors => {
    const errors: FieldErrors = {};
    const trimmedUsername = username.trim();
    const trimmedEmail = email.trim();

    if (!trimmedUsername) {
      errors.username = t('users:validation.usernameRequired');
    } else if (trimmedUsername.length < 3 || trimmedUsername.length > 64) {
      errors.username = t('users:validation.usernameLength');
    } else if (!USERNAME_REGEX.test(trimmedUsername)) {
      errors.username = t('users:validation.usernamePattern');
    }

    if (!trimmedEmail || !EMAIL_REGEX.test(trimmedEmail)) {
      errors.email = t('users:validation.emailInvalid');
    }

    if (password.length < 10) {
      errors.password = t('users:validation.passwordMinLength');
    } else if (password.length > 128) {
      errors.password = t('users:validation.passwordMaxLength');
    }

    return errors;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setApiError(null);

    const errors = validate();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);

    try {
      const created = await usersApi.create({
        username: username.trim(),
        email: email.trim(),
        password,
        role,
        is_active: isActive,
      });
      onCreated(created);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t('users:createModal.title')}
      description={t('users:createModal.description')}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="create-user-form" isLoading={submitting}>
            {submitting ? t('users:createModal.submitting') : t('users:createModal.submit')}
          </Button>
        </>
      }
    >
      <form id="create-user-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label htmlFor="create-user-username" className="block text-sm font-medium text-slate-200">
            {t('users:createModal.usernameLabel')}
          </label>
          <Input
            id="create-user-username"
            name="username"
            value={username}
            onChange={(e) => {
              setUsername(e.target.value);
              if (fieldErrors.username) {
                setFieldErrors((prev) => ({ ...prev, username: undefined }));
              }
            }}
            placeholder={t('users:createModal.usernamePlaceholder')}
            hasError={Boolean(fieldErrors.username)}
            aria-describedby="create-user-username-hint"
          />
          {fieldErrors.username ? (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.username}
            </p>
          ) : (
            <p id="create-user-username-hint" className="text-xs text-slate-400">
              {t('users:createModal.usernameHint')}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label htmlFor="create-user-email" className="block text-sm font-medium text-slate-200">
            {t('users:createModal.emailLabel')}
          </label>
          <Input
            id="create-user-email"
            name="email"
            type="email"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              if (fieldErrors.email) {
                setFieldErrors((prev) => ({ ...prev, email: undefined }));
              }
            }}
            placeholder={t('users:createModal.emailPlaceholder')}
            hasError={Boolean(fieldErrors.email)}
          />
          {fieldErrors.email && (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.email}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label htmlFor="create-user-password" className="block text-sm font-medium text-slate-200">
            {t('users:createModal.passwordLabel')}
          </label>
          <Input
            id="create-user-password"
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
            placeholder={t('users:createModal.passwordPlaceholder')}
            hasError={Boolean(fieldErrors.password)}
            aria-describedby="create-user-password-hint"
          />
          {fieldErrors.password ? (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.password}
            </p>
          ) : (
            <p id="create-user-password-hint" className="text-xs text-slate-400">
              {t('users:createModal.passwordHint')}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label htmlFor="create-user-role" className="block text-sm font-medium text-slate-200">
            {t('users:createModal.roleLabel')}
          </label>
          <Select
            id="create-user-role"
            name="role"
            value={role}
            onChange={(e) => setRole(e.target.value as UserRole)}
          >
            <option value="viewer">{t('common:roles.viewer')}</option>
            <option value="operator">{t('common:roles.operator')}</option>
            <option value="admin">{t('common:roles.admin')}</option>
          </Select>
        </div>

        <label className="flex items-center gap-2.5 pt-1 text-sm text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            checked={isActive}
            onChange={(e) => setIsActive(e.target.checked)}
            className="h-4 w-4 rounded border-slate-600 bg-slate-950 text-sky-500 focus:ring-2 focus:ring-sky-400 focus:ring-offset-0"
          />
          <span>{t('users:createModal.activeLabel')}</span>
        </label>
      </form>
    </Modal>
  );
}
