import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { usersApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import type { UserResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface DeactivateUserModalProps {
  user: UserResponse | null;
  onClose: () => void;
  onDeactivated: (user: UserResponse) => void;
}

export function DeactivateUserModal({ user, onClose, onDeactivated }: DeactivateUserModalProps) {
  const { t } = useTranslation(['users', 'common', 'errors']);

  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (user) {
      setApiError(null);
      setSubmitting(false);
    }
  }, [user]);

  const handleConfirm = async () => {
    if (!user) {
      return;
    }

    setApiError(null);
    setSubmitting(true);

    try {
      const deactivated = await usersApi.deactivate(user.id);
      onDeactivated(deactivated);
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
      size="sm"
      title={t('users:deactivateModal.title')}
      description={
        user ? t('users:deactivateModal.description', { username: user.username }) : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button variant="danger" onClick={handleConfirm} isLoading={submitting}>
            {submitting
              ? t('users:deactivateModal.submitting')
              : t('users:deactivateModal.confirm')}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}
        <Alert variant="warning">{t('users:deactivateModal.warning')}</Alert>
      </div>
    </Modal>
  );
}
