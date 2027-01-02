import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { projectsApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import { isValidGitRemoteUrl, isValidProjectSlug, slugifyProjectName } from '../../lib/utils';
import type { ProjectDetailResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';

interface CreateProjectModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (project: ProjectDetailResponse) => void;
}

interface FieldErrors {
  name?: string;
  slug?: string;
  gitRemoteUrl?: string;
}

export function CreateProjectModal({ open, onClose, onCreated }: CreateProjectModalProps) {
  const { t } = useTranslation(['projects', 'common', 'errors']);

  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [slugTouched, setSlugTouched] = useState(false);
  const [description, setDescription] = useState('');
  const [defaultInventory, setDefaultInventory] = useState('inventory/hosts.yml');
  const [gitRemoteUrl, setGitRemoteUrl] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setName('');
      setSlug('');
      setSlugTouched(false);
      setDescription('');
      setDefaultInventory('inventory/hosts.yml');
      setGitRemoteUrl('');
      setFieldErrors({});
      setApiError(null);
      setSubmitting(false);
    }
  }, [open]);

  const validate = (): FieldErrors => {
    const errors: FieldErrors = {};
    if (!name.trim()) {
      errors.name = t('projects:validation.nameRequired');
    }
    const trimmedSlug = slug.trim();
    if (!trimmedSlug) {
      errors.slug = t('projects:validation.slugRequired');
    } else if (!isValidProjectSlug(trimmedSlug)) {
      errors.slug = t('projects:validation.slugInvalid');
    }
    if (gitRemoteUrl.trim() && !isValidGitRemoteUrl(gitRemoteUrl)) {
      errors.gitRemoteUrl = t('projects:validation.gitUrlInvalid');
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
      const created = await projectsApi.create({
        name: name.trim(),
        slug: slug.trim(),
        description: description.trim() || null,
        default_inventory: defaultInventory.trim() || null,
        git_remote_url: gitRemoteUrl.trim() || null,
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
      title={t('projects:modals.createTitle')}
      description={t('projects:modals.createDescription')}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="create-project-form" isLoading={submitting}>
            {submitting
              ? t('projects:modals.createSubmitting')
              : t('projects:modals.createSubmit')}
          </Button>
        </>
      }
    >
      <form id="create-project-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label htmlFor="create-project-name" className="block text-sm font-medium text-slate-200">
            {t('projects:fields.name')}
          </label>
          <Input
            id="create-project-name"
            name="name"
            value={name}
            onChange={(e) => {
              const nextName = e.target.value;
              setName(nextName);
              if (!slugTouched) {
                setSlug(slugifyProjectName(nextName));
              }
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
          <label htmlFor="create-project-slug" className="block text-sm font-medium text-slate-200">
            {t('projects:fields.slug')}
          </label>
          <Input
            id="create-project-slug"
            name="slug"
            value={slug}
            onChange={(e) => {
              setSlugTouched(true);
              setSlug(e.target.value);
              if (fieldErrors.slug) {
                setFieldErrors((prev) => ({ ...prev, slug: undefined }));
              }
            }}
            placeholder={t('projects:fields.slugPlaceholder')}
            hasError={Boolean(fieldErrors.slug)}
            aria-describedby="create-project-slug-hint"
            className="font-mono"
          />
          {fieldErrors.slug ? (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.slug}
            </p>
          ) : (
            <p id="create-project-slug-hint" className="text-xs text-slate-400">
              {t('projects:fields.slugHint')}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="create-project-description"
            className="block text-sm font-medium text-slate-200"
          >
            {t('projects:fields.description')}
          </label>
          <textarea
            id="create-project-description"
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
            htmlFor="create-project-inventory"
            className="block text-sm font-medium text-slate-200"
          >
            {t('projects:fields.defaultInventory')}
          </label>
          <Input
            id="create-project-inventory"
            name="default_inventory"
            value={defaultInventory}
            onChange={(e) => setDefaultInventory(e.target.value)}
            placeholder={t('projects:fields.defaultInventoryPlaceholder')}
            className="font-mono"
          />
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="create-project-git-remote"
            className="block text-sm font-medium text-slate-200"
          >
            {t('projects:fields.gitRemoteUrl')}
          </label>
          <Input
            id="create-project-git-remote"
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
            aria-describedby="create-project-git-hint"
          />
          {fieldErrors.gitRemoteUrl ? (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.gitRemoteUrl}
            </p>
          ) : (
            <p id="create-project-git-hint" className="text-xs text-slate-400">
              {t('projects:fields.gitRemoteUrlHint')}
            </p>
          )}
        </div>
      </form>
    </Modal>
  );
}
