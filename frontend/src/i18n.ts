import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import authEn from './locales/en/auth.json';
import commonEn from './locales/en/common.json';
import errorsEn from './locales/en/errors.json';
import tokensEn from './locales/en/tokens.json';
import usersEn from './locales/en/users.json';

export const resources = {
  en: {
    common: commonEn,
    auth: authEn,
    users: usersEn,
    tokens: tokensEn,
    errors: errorsEn,
  },
} as const;

void i18n.use(initReactI18next).init({
  resources,
  lng: 'en',
  fallbackLng: 'en',
  defaultNS: 'common',
  ns: ['common', 'auth', 'users', 'tokens', 'errors'],
  interpolation: {
    escapeValue: false,
  },
});

export default i18n;
