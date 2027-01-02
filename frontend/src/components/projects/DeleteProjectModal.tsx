import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { projectsApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import type { ProjectResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface DeleteProjectModalProps {
  project: ProjectResponse | null;
  onClose: () => void;
  onDeleted: (project: ProjectResponse) => void;
}

export function DeleteProjectModal({ project, onClose, onDeleted }: DeleteProjectModalProps) {
  const { t } = useTranslation(['projects', 'common', 'errors']);

  const [deleteFiles, setDeleteFiles] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (project) {
      setDeleteFiles(false);
      setApiError(null);
      setDeleting(false);
    }
  }, [project]);

  const handleConfirm = async () => {
    if (!project) {
      return;
    }
    setApiError(null);
    setDeleting(true);
    try {
      await projectsApi.delete(project.id, deleteFiles);
      onDeleted(project);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <Modal
      open={project !== null}
      onClose={onClose}
      size="sm"
      title={t('projects:modals.deleteTitle')}
      description={
        project
          ? t('projects:modals.deleteDescription', { name: project.name, slug: project.slug })
          : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={deleting}>
            {t('common:actions.cancel')}
          </Button>
          <Button variant="danger" onClick={handleConfirm} isLoading={deleting}>
            {deleting
              ? t('projects:modals.deleteDeleting')
              : t('projects:modals.deleteConfirm')}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <label className="flex items-start gap-3 rounded-xl border border-slate-800 bg-slate-950/70 p-3.5 text-sm text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            checked={deleteFiles}
            onChange={(e) => setDeleteFiles(e.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-950 text-rose-500 focus:ring-2 focus:ring-rose-400 focus:ring-offset-0"
          />
          <span>{t('projects:fields.deleteFilesLabel')}</span>
        </label>

        {deleteFiles && (
          <Alert variant="danger">{t('projects:fields.deleteFilesWarning')}</Alert>
        )}
      </div>
    </Modal>
  );
}
