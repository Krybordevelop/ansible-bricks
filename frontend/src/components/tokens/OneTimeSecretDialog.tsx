import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Check, Copy } from 'lucide-react';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { useToast } from '../ui/ToastContext';

interface OneTimeSecretDialogProps {
  tokenSecret: string | null;
  onAcknowledge: () => void;
}

async function copySecretToClipboard(value: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      // Fall through to legacy textarea fallback
    }
  }

  if (typeof document === 'undefined') {
    return false;
  }

  const textarea = document.createElement('textarea');
  textarea.value = value;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.opacity = '0';
  document.body.appendChild(textarea);
  try {
    textarea.select();
    return typeof document.execCommand === 'function' && document.execCommand('copy');
  } catch {
    return false;
  } finally {
    document.body.removeChild(textarea);
  }
}

export function OneTimeSecretDialog({ tokenSecret, onAcknowledge }: OneTimeSecretDialogProps) {
  const { t } = useTranslation(['tokens', 'common']);
  const { addToast } = useToast();

  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);

  useEffect(() => {
    setCopied(false);
    setCopyFailed(false);
  }, [tokenSecret]);

  const handleCopy = async () => {
    if (!tokenSecret) {
      return;
    }
    setCopyFailed(false);
    const success = await copySecretToClipboard(tokenSecret);
    if (success) {
      setCopied(true);
      addToast(t('tokens:toasts.copied'), 'success');
    } else {
      setCopyFailed(true);
    }
  };

  return (
    <Modal
      open={tokenSecret !== null}
      onClose={onAcknowledge}
      disableBackdropClose
      disableEscapeClose
      hideCloseButton
      title={t('tokens:secretDialog.title')}
      footer={
        <Button variant="primary" onClick={onAcknowledge}>
          {t('tokens:secretDialog.acknowledgeButton')}
        </Button>
      }
    >
      <div className="space-y-4">
        <Alert variant="warning" title={t('tokens:secretDialog.warningTitle')}>
          {t('tokens:secretDialog.warningBody')}
        </Alert>

        <div className="space-y-1.5">
          <label
            htmlFor="pat-one-time-secret"
            className="block text-sm font-medium text-slate-200"
          >
            {t('tokens:secretDialog.tokenLabel')}
          </label>
          <div className="flex flex-col sm:flex-row gap-2">
            <Input
              id="pat-one-time-secret"
              type="text"
              readOnly
              value={tokenSecret ?? ''}
              onFocus={(e) => e.currentTarget.select()}
              className="font-mono text-xs text-emerald-300 bg-slate-950 border-slate-700"
            />
            <Button
              variant="secondary"
              onClick={handleCopy}
              leftIcon={
                copied ? (
                  <Check className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                ) : (
                  <Copy className="h-4 w-4" aria-hidden="true" />
                )
              }
              className="shrink-0"
            >
              {copied
                ? t('tokens:secretDialog.copiedButton')
                : t('tokens:secretDialog.copyButton')}
            </Button>
          </div>
          {copyFailed && (
            <p role="alert" className="text-xs text-rose-400">
              {t('tokens:secretDialog.copyFailed')}
            </p>
          )}
        </div>
      </div>
    </Modal>
  );
}
