import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { credentialsApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import type { CredentialResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface DeleteCredentialModalProps {
  credential: CredentialResponse | null;
  onClose: () => void;
  onDeleted: (credential: CredentialResponse) => void;
}

export function DeleteCredentialModal({
  credential,
  onClose,
  onDeleted,
}: DeleteCredentialModalProps) {
  const { t } = useTranslation(['credentials', 'common', 'errors']);

  const [apiError, setApiError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (credential) {
      setApiError(null);
      setDeleting(false);
    }
  }, [credential]);

  const handleConfirm = async () => {
    if (!credential) {
      return;
    }
    setApiError(null);
    setDeleting(true);
    try {
      await credentialsApi.delete(credential.id);
      onDeleted(credential);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <Modal
      open={credential !== null}
      onClose={onClose}
      size="sm"
      title={t('credentials:modals.deleteTitle')}
      description={
        credential
          ? t('credentials:modals.deleteDescription', { name: credential.name })
          : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={deleting}>
            {t('common:actions.cancel')}
          </Button>
          <Button variant="danger" onClick={handleConfirm} isLoading={deleting}>
            {deleting
              ? t('credentials:modals.deleteDeleting')
              : t('credentials:modals.deleteConfirm')}
          </Button>
        </>
      }
    >
      {apiError && <Alert variant="danger">{apiError}</Alert>}
    </Modal>
  );
}
