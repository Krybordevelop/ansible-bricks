import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { tokensApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import type { PatResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface RevokeTokenModalProps {
  token: PatResponse | null;
  onClose: () => void;
  onRevoked: (token: PatResponse) => void;
}

export function RevokeTokenModal({ token, onClose, onRevoked }: RevokeTokenModalProps) {
  const { t } = useTranslation(['tokens', 'common', 'errors']);

  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (token) {
      setApiError(null);
      setSubmitting(false);
    }
  }, [token]);

  const handleConfirm = async () => {
    if (!token) {
      return;
    }

    setApiError(null);
    setSubmitting(true);

    try {
      await tokensApi.revoke(token.id);
      onRevoked(token);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={token !== null}
      onClose={onClose}
      size="sm"
      title={t('tokens:revokeModal.title')}
      description={
        token
          ? t('tokens:revokeModal.description', {
              name: token.name,
              prefix: token.token_prefix,
            })
          : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button variant="danger" onClick={handleConfirm} isLoading={submitting}>
            {submitting ? t('tokens:revokeModal.submitting') : t('tokens:revokeModal.confirm')}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}
        <Alert variant="warning">{t('tokens:revokeModal.warning')}</Alert>
      </div>
    </Modal>
  );
}
