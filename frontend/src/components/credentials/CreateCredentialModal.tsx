import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Eye, EyeOff } from 'lucide-react';
import { credentialsApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import { cn } from '../../lib/utils';
import type { CredentialKind, CredentialResponse, ProjectResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Select } from '../ui/Select';

interface CreateCredentialModalProps {
  open: boolean;
  projects: ProjectResponse[];
  defaultProjectId?: string | null;
  onClose: () => void;
  onCreated: (credential: CredentialResponse) => void;
}

interface FieldErrors {
  name?: string;
  secret?: string;
}

const CREDENTIAL_KINDS: CredentialKind[] = [
  'ssh_key',
  'ssh_password',
  'become_password',
  'vault_password',
];

export function CreateCredentialModal({
  open,
  projects,
  defaultProjectId = null,
  onClose,
  onCreated,
}: CreateCredentialModalProps) {
  const { t } = useTranslation(['credentials', 'common', 'errors']);

  const [name, setName] = useState('');
  const [kind, setKind] = useState<CredentialKind>('ssh_key');
  const [projectId, setProjectId] = useState<string>(defaultProjectId ?? '');
  const [username, setUsername] = useState('');
  const [secret, setSecret] = useState('');
  const [showSecret, setShowSecret] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setName('');
      setKind('ssh_key');
      setProjectId(defaultProjectId ?? '');
      setUsername('');
      setSecret('');
      setShowSecret(false);
      setFieldErrors({});
      setApiError(null);
      setSubmitting(false);
    } else {
      setSecret('');
      setShowSecret(false);
    }
  }, [open, defaultProjectId]);

  const handleClose = () => {
    setSecret('');
    setShowSecret(false);
    onClose();
  };

  const validate = (): FieldErrors => {
    const errors: FieldErrors = {};
    if (!name.trim()) {
      errors.name = t('credentials:validation.nameRequired');
    }
    if (secret.length === 0) {
      errors.secret = t('credentials:validation.secretRequired');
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
      const created = await credentialsApi.create({
        name: name.trim(),
        kind,
        project_id: projectId || null,
        username: username.trim() || null,
        secret,
      });
      setSecret('');
      setShowSecret(false);
      onCreated(created);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  const isKeyKind = kind === 'ssh_key';

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={t('credentials:modals.createTitle')}
      description={t('credentials:modals.createDescription')}
      footer={
        <>
          <Button variant="outline" onClick={handleClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="create-credential-form" isLoading={submitting}>
            {submitting
              ? t('credentials:modals.createSubmitting')
              : t('credentials:modals.createSubmit')}
          </Button>
        </>
      }
    >
      <form id="create-credential-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label
            htmlFor="create-credential-name"
            className="block text-sm font-medium text-slate-200"
          >
            {t('credentials:fields.name')}
          </label>
          <Input
            id="create-credential-name"
            name="name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (fieldErrors.name) {
                setFieldErrors((prev) => ({ ...prev, name: undefined }));
              }
            }}
            placeholder={t('credentials:fields.namePlaceholder')}
            hasError={Boolean(fieldErrors.name)}
          />
          {fieldErrors.name && (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.name}
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label
              htmlFor="create-credential-kind"
              className="block text-sm font-medium text-slate-200"
            >
              {t('credentials:fields.kind')}
            </label>
            <Select
              id="create-credential-kind"
              name="kind"
              value={kind}
              onChange={(e) => setKind(e.target.value as CredentialKind)}
            >
              {CREDENTIAL_KINDS.map((option) => (
                <option key={option} value={option}>
                  {t(`credentials:kinds.${option}`)}
                </option>
              ))}
            </Select>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="create-credential-scope"
              className="block text-sm font-medium text-slate-200"
            >
              {t('credentials:fields.scope')}
            </label>
            <Select
              id="create-credential-scope"
              name="project_id"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
            >
              <option value="">{t('credentials:fields.scopeGlobal')}</option>
              {projects.map((proj) => (
                <option key={proj.id} value={proj.id}>
                  {proj.name}
                </option>
              ))}
            </Select>
          </div>
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="create-credential-username"
            className="block text-sm font-medium text-slate-200"
          >
            {t('credentials:fields.username')}
          </label>
          <Input
            id="create-credential-username"
            name="username"
            autoComplete="off"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder={t('credentials:fields.usernamePlaceholder')}
          />
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="create-credential-secret"
              className="block text-sm font-medium text-slate-200"
            >
              {t('credentials:fields.secret')}
            </label>
            <button
              type="button"
              onClick={() => setShowSecret((prev) => !prev)}
              aria-pressed={showSecret}
              aria-label={t('credentials:actions.toggleSecretVisibility')}
              className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium text-slate-400 hover:bg-slate-800 hover:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 cursor-pointer"
            >
              {showSecret ? (
                <>
                  <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t('credentials:actions.hideSecret')}</span>
                </>
              ) : (
                <>
                  <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t('credentials:actions.showSecret')}</span>
                </>
              )}
            </button>
          </div>

          {isKeyKind ? (
            <textarea
              id="create-credential-secret"
              name="secret"
              rows={5}
              value={secret}
              autoComplete="off"
              spellCheck={false}
              autoCorrect="off"
              autoCapitalize="off"
              onChange={(e) => {
                setSecret(e.target.value);
                if (fieldErrors.secret) {
                  setFieldErrors((prev) => ({ ...prev, secret: undefined }));
                }
              }}
              placeholder={t('credentials:fields.secretPlaceholderKey')}
              aria-invalid={Boolean(fieldErrors.secret) || undefined}
              className={cn(
                'w-full rounded-lg border bg-slate-950/90 px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-500 transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:border-sky-400',
                fieldErrors.secret ? 'border-rose-500/80' : 'border-slate-700/90 hover:border-slate-600',
                !showSecret && 'secret-masked'
              )}
            />
          ) : (
            <Input
              id="create-credential-secret"
              name="secret"
              type={showSecret ? 'text' : 'password'}
              value={secret}
              autoComplete="off"
              spellCheck={false}
              autoCorrect="off"
              autoCapitalize="off"
              onChange={(e) => {
                setSecret(e.target.value);
                if (fieldErrors.secret) {
                  setFieldErrors((prev) => ({ ...prev, secret: undefined }));
                }
              }}
              placeholder={t('credentials:fields.secretPlaceholderPassword')}
              hasError={Boolean(fieldErrors.secret)}
            />
          )}

          {fieldErrors.secret && (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.secret}
            </p>
          )}
          <p className="text-xs text-slate-400">{t('credentials:fields.secretNeverShownNote')}</p>
        </div>
      </form>
    </Modal>
  );
}
