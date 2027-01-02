import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { inventoryApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import { isValidHostName } from '../../lib/utils';
import { validateYamlMapping } from '../../lib/yaml-validator';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Select } from '../ui/Select';

interface AddHostModalProps {
  open: boolean;
  projectId: string;
  inventoryPath?: string;
  existingGroups: string[];
  onClose: () => void;
  onSaved: (hostName: string) => void;
}

interface FieldErrors {
  name?: string;
  vars?: string;
}

export function AddHostModal({
  open,
  projectId,
  inventoryPath,
  existingGroups,
  onClose,
  onSaved,
}: AddHostModalProps) {
  const { t } = useTranslation(['inventory', 'common', 'errors']);

  const [name, setName] = useState('');
  const [group, setGroup] = useState('all');
  const [inlineVars, setInlineVars] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const groupOptions = existingGroups.includes('all')
    ? existingGroups
    : ['all', ...existingGroups];

  useEffect(() => {
    if (open) {
      setName('');
      setGroup('all');
      setInlineVars('');
      setFieldErrors({});
      setApiError(null);
      setSubmitting(false);
    }
  }, [open]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setApiError(null);

    const errors: FieldErrors = {};
    const trimmedName = name.trim();
    if (!trimmedName) {
      errors.name = t('inventory:validation.identifierRequired');
    } else if (!isValidHostName(trimmedName)) {
      errors.name = t('inventory:validation.identifierInvalid');
    }

    const parsedVars = validateYamlMapping(inlineVars);
    if (!parsedVars.ok) {
      errors.vars =
        parsedVars.reason === 'not_mapping'
          ? t('inventory:validation.yamlMustBeMapping')
          : t('inventory:validation.yamlInvalid');
    }

    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);

    try {
      const varsPayload =
        parsedVars.ok && Object.keys(parsedVars.data).length > 0 ? parsedVars.data : undefined;
      const result = await inventoryApi.upsertHost(
        projectId,
        {
          name: trimmedName,
          group: group || 'all',
          vars: varsPayload,
        },
        inventoryPath
      );
      onSaved(result.name);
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
      title={t('inventory:modals.addHostTitle')}
      description={t('inventory:modals.addHostDescription')}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="add-host-form" isLoading={submitting}>
            {submitting
              ? t('inventory:modals.addHostSubmitting')
              : t('inventory:modals.addHostSubmit')}
          </Button>
        </>
      }
    >
      <form id="add-host-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label htmlFor="add-host-name" className="block text-sm font-medium text-slate-200">
            {t('inventory:fields.hostName')}
          </label>
          <Input
            id="add-host-name"
            name="name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (fieldErrors.name) {
                setFieldErrors((prev) => ({ ...prev, name: undefined }));
              }
            }}
            placeholder={t('inventory:fields.hostNamePlaceholder')}
            hasError={Boolean(fieldErrors.name)}
            aria-describedby="add-host-name-hint"
            className="font-mono"
          />
          {fieldErrors.name ? (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.name}
            </p>
          ) : (
            <p id="add-host-name-hint" className="text-xs text-slate-400">
              {t('inventory:fields.hostNameHint')}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <label htmlFor="add-host-group" className="block text-sm font-medium text-slate-200">
            {t('inventory:fields.targetGroup')}
          </label>
          <Select
            id="add-host-group"
            name="group"
            value={group}
            onChange={(e) => setGroup(e.target.value)}
          >
            {groupOptions.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </Select>
        </div>

        <div className="space-y-1.5">
          <label htmlFor="add-host-vars" className="block text-sm font-medium text-slate-200">
            {t('inventory:fields.inlineVarsLabel')}
          </label>
          <textarea
            id="add-host-vars"
            rows={4}
            value={inlineVars}
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => {
              setInlineVars(e.target.value);
              if (fieldErrors.vars) {
                setFieldErrors((prev) => ({ ...prev, vars: undefined }));
              }
            }}
            placeholder={t('inventory:varsEditor.yamlPlaceholder')}
            className="w-full rounded-lg border border-slate-700/90 bg-slate-950/90 px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          />
          {fieldErrors.vars ? (
            <p role="alert" className="text-xs text-rose-400">
              {fieldErrors.vars}
            </p>
          ) : (
            <p className="text-xs text-slate-400">{t('inventory:fields.inlineVarsHint')}</p>
          )}
        </div>
      </form>
    </Modal>
  );
}
