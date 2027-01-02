import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { projectsApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import { isValidGitRemoteUrl } from '../../lib/utils';
import type { ProjectDetailResponse, ProjectResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';

interface EditProjectModalProps {
  project: ProjectResponse | null;
  onClose: () => void;
  onUpdated: (project: ProjectDetailResponse) => void;
}

interface FieldErrors {
  name?: string;
  gitRemoteUrl?: string;
}

export function EditProjectModal({ project, onClose, onUpdated }: EditProjectModalProps) {
  const { t } = useTranslation(['projects', 'common', 'errors']);

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [defaultInventory, setDefaultInventory] = useState('');
  const [gitRemoteUrl, setGitRemoteUrl] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (project) {
      setName(project.name);
      setDescription(project.description ?? '');
      setDefaultInventory(project.default_inventory ?? '');
      setGitRemoteUrl(project.git_remote_url ?? '');
      setFieldErrors({});
      setApiError(null);
      setSubmitting(false);
    }
  }, [project]);

  const validate = (): FieldErrors => {
    const errors: FieldErrors = {};
    if (!name.trim()) {
      errors.name = t('projects:validation.nameRequired');
    }
    if (gitRemoteUrl.trim() && !isValidGitRemoteUrl(gitRemoteUrl)) {
      errors.gitRemoteUrl = t('projects:validation.gitUrlInvalid');
    }
    return errors;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!project) {
      return;
    }
    setApiError(null);

    const errors = validate();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);

    try {
      const updated = await projectsApi.update(project.id, {
        name: name.trim(),
        description: description.trim() || null,
        default_inventory: defaultInventory.trim() || null,
        git_remote_url: gitRemoteUrl.trim() || null,
      });
      onUpdated(updated);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={project !== null}
      onClose={onClose}
      title={t('projects:modals.editTitle')}
      description={
        project ? t('projects:modals.editDescription', { name: project.name }) : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="edit-project-form" isLoading={submitting}>
            {submitting ? t('projects:modals.editSubmitting') : t('projects:modals.editSubmit')}
          </Button>
        </>
      }
    >
      <form id="edit-project-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label htmlFor="edit-project-slug" className="block text-sm font-medium text-slate-200">
            {t('projects:fields.slug')}
          </label>
          <Input
            id="edit-project-slug"
            value={project?.slug ?? ''}
            disabled
            className="font-mono"
            aria-describedby="edit-project-slug-hint"
          />
          <p id="edit-project-slug-hint" className="text-xs text-slate-400">
            {t('projects:fields.slugImmutable')}
          </p>
        </div>

        <div className="space-y-1.5">
          <label htmlFor="edit-project-name" className="block text-sm font-medium text-slate-200">
            {t('projects:fields.name')}
          </label>
          <Input
            id="edit-project-name"
            name="name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (fieldErrors.name) {
                setFieldErrors((prev) => ({ ...prev, name: undefined }));
              }
            }}
            placeholder={t('projects:fields.namePlaceholder')}
            hasError={Boolean(fieldErrors.name)}
          />
          {fieldErrors.name && (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.name}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="edit-project-description"
            className="block text-sm font-medium text-slate-200"
          >
            {t('projects:fields.description')}
          </label>
          <textarea
            id="edit-project-description"
            name="description"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder={t('projects:fields.descriptionPlaceholder')}
            className="w-full rounded-lg border border-slate-700/90 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 transition-colors hover:border-slate-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:border-sky-400"
          />
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="edit-project-inventory"
            className="block text-sm font-medium text-slate-200"
          >
            {t('projects:fields.defaultInventory')}
          </label>
          <Input
            id="edit-project-inventory"
            name="default_inventory"
            value={defaultInventory}
            onChange={(e) => setDefaultInventory(e.target.value)}
            placeholder={t('projects:fields.defaultInventoryPlaceholder')}
            className="font-mono"
          />
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="edit-project-git-remote"
            className="block text-sm font-medium text-slate-200"
          >
            {t('projects:fields.gitRemoteUrl')}
          </label>
          <Input
            id="edit-project-git-remote"
            name="git_remote_url"
            value={gitRemoteUrl}
            onChange={(e) => {
              setGitRemoteUrl(e.target.value);
              if (fieldErrors.gitRemoteUrl) {
                setFieldErrors((prev) => ({ ...prev, gitRemoteUrl: undefined }));
              }
            }}
            placeholder={t('projects:fields.gitRemoteUrlPlaceholder')}
            hasError={Boolean(fieldErrors.gitRemoteUrl)}
          />
          {fieldErrors.gitRemoteUrl && (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.gitRemoteUrl}
            </p>
          )}
        </div>
      </form>
    </Modal>
  );
}
