import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { tokensApi } from '../../lib/api-client';
import { getLocalizedErrorMessage } from '../../lib/errors';
import type { PatCreateResponse } from '../../types/api';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Select } from '../ui/Select';

type ExpirationPreset = 'never' | '7' | '30' | '90' | '365' | 'custom';

interface CreateTokenModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (created: PatCreateResponse) => void;
}

interface FieldErrors {
  name?: string;
  customDays?: string;
}

export function CreateTokenModal({ open, onClose, onCreated }: CreateTokenModalProps) {
  const { t } = useTranslation(['tokens', 'common', 'errors']);

  const [name, setName] = useState('');
  const [preset, setPreset] = useState<ExpirationPreset>('30');
  const [customDays, setCustomDays] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setName('');
      setPreset('30');
      setCustomDays('');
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
      errors.name = t('tokens:validation.nameRequired');
    } else if (trimmedName.length > 100) {
      errors.name = t('tokens:validation.nameMaxLength');
    }

    let expiresInDays: number | null = null;
    if (preset === 'never') {
      expiresInDays = null;
    } else if (preset === 'custom') {
      const parsed = Number(customDays);
      if (
        !customDays.trim() ||
        !Number.isInteger(parsed) ||
        parsed < 1 ||
        parsed > 365
      ) {
        errors.customDays = t('tokens:validation.expiresRange');
      } else {
        expiresInDays = parsed;
      }
    } else {
      expiresInDays = Number(preset);
    }

    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);

    try {
      const created = await tokensApi.create({
        name: trimmedName,
        expires_in_days: expiresInDays,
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
      title={t('tokens:createModal.title')}
      description={t('tokens:createModal.description')}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" form="create-token-form" isLoading={submitting}>
            {submitting ? t('tokens:createModal.submitting') : t('tokens:createModal.submit')}
          </Button>
        </>
      }
    >
      <form id="create-token-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {apiError && <Alert variant="danger">{apiError}</Alert>}

        <div className="space-y-1.5">
          <label htmlFor="create-token-name" className="block text-sm font-medium text-slate-200">
            {t('tokens:createModal.nameLabel')}
          </label>
          <Input
            id="create-token-name"
            name="name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (fieldErrors.name) {
                setFieldErrors((prev) => ({ ...prev, name: undefined }));
              }
            }}
            placeholder={t('tokens:createModal.namePlaceholder')}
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
            htmlFor="create-token-expiration"
            className="block text-sm font-medium text-slate-200"
          >
            {t('tokens:createModal.expirationLabel')}
          </label>
          <Select
            id="create-token-expiration"
            name="expiration"
            value={preset}
            onChange={(e) => {
              setPreset(e.target.value as ExpirationPreset);
              setFieldErrors((prev) => ({ ...prev, customDays: undefined }));
            }}
          >
            <option value="never">{t('tokens:createModal.expirationNever')}</option>
            <option value="7">{t('tokens:createModal.expirationPreset7')}</option>
            <option value="30">{t('tokens:createModal.expirationPreset30')}</option>
            <option value="90">{t('tokens:createModal.expirationPreset90')}</option>
            <option value="365">{t('tokens:createModal.expirationPreset365')}</option>
            <option value="custom">{t('tokens:createModal.expirationCustom')}</option>
          </Select>
        </div>

        {preset === 'custom' && (
          <div className="space-y-1.5">
            <label
              htmlFor="create-token-custom-days"
              className="block text-sm font-medium text-slate-200"
            >
              {t('tokens:createModal.customDaysLabel')}
            </label>
            <Input
              id="create-token-custom-days"
              name="customDays"
              type="number"
              min={1}
              max={365}
              step={1}
              value={customDays}
              onChange={(e) => {
                setCustomDays(e.target.value);
                if (fieldErrors.customDays) {
                  setFieldErrors((prev) => ({ ...prev, customDays: undefined }));
                }
              }}
              placeholder={t('tokens:createModal.customDaysPlaceholder')}
              hasError={Boolean(fieldErrors.customDays)}
              aria-describedby="create-token-custom-days-hint"
            />
            {fieldErrors.customDays ? (
              <p role="alert" className="text-xs text-rose-400">
                {fieldErrors.customDays}
              </p>
            ) : (
              <p id="create-token-custom-days-hint" className="text-xs text-slate-400">
                {t('tokens:createModal.customDaysHint')}
              </p>
            )}
          </div>
        )}
      </form>
    </Modal>
  );
}
