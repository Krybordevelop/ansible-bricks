import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { inventoryApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import type { InventoryHostNode } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import { Select } from '../ui/Select';

interface DeleteHostModalProps {
  projectId: string;
  inventoryPath?: string;
  host: InventoryHostNode | null;
  onClose: () => void;
  onDeleted: (hostName: string) => void;
}

export function DeleteHostModal({
  projectId,
  inventoryPath,
  host,
  onClose,
  onDeleted,
}: DeleteHostModalProps) {
  const { t } = useTranslation(['inventory', 'common', 'errors']);

  const [scopeGroup, setScopeGroup] = useState('');
  const [apiError, setApiError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (host) {
      setScopeGroup('');
      setApiError(null);
      setDeleting(false);
    }
  }, [host]);

  const handleConfirm = async () => {
    if (!host) {
      return;
    }
    setApiError(null);
    setDeleting(true);
    try {
      await inventoryApi.deleteHost(projectId, host.name, {
        group: scopeGroup || undefined,
        inventoryPath,
      });
      onDeleted(host.name);
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <Modal
      open={host !== null}
      onClose={onClose}
      size="sm"
      title={t('inventory:modals.deleteHostTitle')}
      description={
        host ? t('inventory:modals.deleteHostDescription', { name: host.name }) : undefined
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={deleting}>
            {t('common:actions.cancel')}
          </Button>
          <Button variant="danger" onClick={handleConfirm} isLoading={deleting}>
            {deleting
              ? t('inventory:modals.deleteHostDeleting')
              : t('inventory:modals.deleteHostConfirm')}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        {host && host.groups.length > 0 && (
          <div className="space-y-1.5">
            <label
              htmlFor="delete-host-scope"
              className="block text-sm font-medium text-slate-200"
            >
              {t('inventory:modals.deleteHostScopeLabel')}
            </label>
            <Select
              id="delete-host-scope"
              value={scopeGroup}
              onChange={(e) => setScopeGroup(e.target.value)}
            >
              <option value="">{t('inventory:modals.removeHostAllGroups')}</option>
              {host.groups.map((groupName) => (
                <option key={groupName} value={groupName}>
                  {t('inventory:modals.removeHostSingleGroup', { group: groupName })}
                </option>
              ))}
            </Select>
          </div>
        )}
      </div>
    </Modal>
  );
}
