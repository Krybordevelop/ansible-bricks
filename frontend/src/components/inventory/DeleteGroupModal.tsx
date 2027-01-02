import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { inventoryApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import type { InventoryGroupNode } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';

interface DeleteGroupModalProps {
  projectId: string;
  inventoryPath?: string;
  group: InventoryGroupNode | null;
  onClose: () => void;
  onDeleted: (groupName: string) => void;
}

export function DeleteGroupModal({
  projectId,
  inventoryPath,
  group,
  onClose,
  onDeleted,
}: DeleteGroupModalProps) {
  const { t } = useTranslation(['inventory', 'common', 'errors']);

  const [apiError, setApiError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (group) {
      setApiError(null);
      setDeleting(false);
    }
  }, [group]);

  const isReserved = group?.name === 'all';

  const handleConfirm = async () => {
    if (!group || isReserved) {
      return;
    }
    setApiError(null);
    setDeleting(true);
    try {
      await inventoryApi.deleteGroup(projectId, group.name, inventoryPath);
      onDeleted(group.name);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <Modal
      open={group !== null}
      onClose={onClose}
      size="sm"
      title={t('inventory:modals.deleteGroupTitle')}
      description={
        group ? t('inventory:modals.deleteGroupDescription', { name: group.name }) : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={deleting}>
            {t('common:actions.cancel')}
          </Button>
          <Button
            variant="danger"
            onClick={handleConfirm}
            disabled={isReserved}
            isLoading={deleting}
          >
            {deleting
              ? t('inventory:modals.deleteGroupDeleting')
              : t('inventory:modals.deleteGroupConfirm')}
          </Button>
        </>
      }
    >
      {isReserved && <Alert variant="warning">{t('inventory:table.reservedGroupTooltip')}</Alert>}
      {apiError && <Alert variant="danger">{apiError}</Alert>}
    </Modal>
  );
}
