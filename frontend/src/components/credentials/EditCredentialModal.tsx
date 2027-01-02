import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Eye, EyeOff } from 'lucide-react';
import { credentialsApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import { cn } from '../../lib/utils';
import type { CredentialResponse, CredentialUpdateRequest, ProjectResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Select } from '../ui/Select';

interface EditCredentialModalProps {
  credential: CredentialResponse | null;
  projects: ProjectResponse[];
  onClose: () => void;
  onUpdated: (credential: CredentialResponse) => void;
}

export function EditCredentialModal({
  credential,
  projects,
  onClose,
  onUpdated,
}: EditCredentialModalProps) {
  const { t } = useTranslation(['credentials', 'common', 'errors']);

  const [name, setName] = useState('');
  const [projectId, setProjectId] = useState('');
  const [username, setUsername] = useState('');
  const [secret, setSecret] = useState('');
  const [showSecret, setShowSecret] = useState(false);
  const [nameError, setNameError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (credential) {
      setName(credential.name);
      setProjectId(credential.project_id ?? '');
      setUsername(credential.username ?? '');
      setSecret('');
      setShowSecret(false);
      setNameError(null);
      setApiError(null);
      setSubmitting(false);
    } else {
      setSecret('');
      setShowSecret(false);
    }
  }, [credential]);

  const handleClose = () => {
    setSecret('');
    setShowSecret(false);
    onClose();
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!credential) {
      return;
    }
    setApiError(null);

    if (!name.trim()) {
      setNameError(t('credentials:validation.nameRequired'));
      return;
    }

    setNameError(null);
    setSubmitting(true);

    const payload: CredentialUpdateRequest = {
      name: name.trim(),
      project_id: projectId || null,
      username: username.trim() || null,
    };

    // Only include secret when rotating; omit completely to keep existing encrypted secret.
    if (secret.length > 0) {
      payload.secret = secret;
    }

    try {
      const updated = await credentialsApi.update(credential.id, payload);
      setSecret('');
      setShowSecret(false);
      onUpdated(updated);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  const isKeyKind = credential?.kind === 'ssh_key';

  return (
    <Modal
      open={credential !== null}
      onClose={handleClose}
      title={t('credentials:modals.editTitle')}
      description={
        credential ? t('credentials:modals.editDescription', { name: credential.name }) : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={handleClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="edit-credential-form" isLoading={submitting}>
            {submitting
              ? t('credentials:modals.editSubmitting')
              : t('credentials:modals.editSubmit')}
          </Button>
        </>
      }
    >
      <form id="edit-credential-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label
            htmlFor="edit-credential-kind"
            className="block text-sm font-medium text-slate-200"
          >
            {t('credentials:fields.kind')}
          </label>
          <Input
            id="edit-credential-kind"
            value={credential ? t(`credentials:kinds.${credential.kind}`) : ''}
            disabled
            aria-describedby="edit-credential-kind-hint"
          />
          <p id="edit-credential-kind-hint" className="text-xs text-slate-400">
            {t('credentials:fields.kindImmutable')}
          </p>
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="edit-credential-name"
            className="block text-sm font-medium text-slate-200"
          >
            {t('credentials:fields.name')}
          </label>
          <Input
            id="edit-credential-name"
            name="name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (nameError) {
                setNameError(null);
              }
            }}
            hasError={Boolean(nameError)}
          />
          {nameError && (
            <p role="alert" className="text-xs text-rose-400">
              {nameError}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="edit-credential-scope"
            className="block text-sm font-medium text-slate-200"
          >
            {t('credentials:fields.scope')}
          </label>
          <Select
            id="edit-credential-scope"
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

        <div className="space-y-1.5">
          <label
            htmlFor="edit-credential-username"
            className="block text-sm font-medium text-slate-200"
          >
            {t('credentials:fields.username')}
          </label>
          <Input
            id="edit-credential-username"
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
              htmlFor="edit-credential-secret"
              className="block text-sm font-medium text-slate-200"
            >
              {t('credentials:fields.rotateSecretLabel')}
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
              id="edit-credential-secret"
              name="secret"
              rows={4}
              value={secret}
              autoComplete="off"
              spellCheck={false}
              autoCorrect="off"
              autoCapitalize="off"
              onChange={(e) => setSecret(e.target.value)}
              placeholder={t('credentials:fields.secretPlaceholderKey')}
              aria-describedby="edit-credential-secret-hint"
              className={cn(
                'w-full rounded-lg border border-slate-700/90 bg-slate-950/90 px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-500 transition-colors hover:border-slate-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:border-sky-400',
                !showSecret && 'secret-masked'
              )}
            />
          ) : (
            <Input
              id="edit-credential-secret"
              name="secret"
              type={showSecret ? 'text' : 'password'}
              value={secret}
              autoComplete="off"
              spellCheck={false}
              autoCorrect="off"
              autoCapitalize="off"
              onChange={(e) => setSecret(e.target.value)}
              placeholder={t('credentials:fields.secretPlaceholderPassword')}
              aria-describedby="edit-credential-secret-hint"
            />
          )}
          <p id="edit-credential-secret-hint" className="text-xs text-slate-400">
            {t('credentials:fields.rotateSecretHint')}
          </p>
        </div>
      </form>
    </Modal>
  );
}
