import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import '../i18n';
import { App } from '../App';

describe('App bootstrap', () => {
  it('renders localized English shell headings and status badge', () => {
    render(<App />);
    expect(screen.getByRole('heading', { name: 'Ansiblete' })).toBeInTheDocument();
    expect(screen.getByText('Foundation Ready')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open API Docs' })).toHaveAttribute(
      'href',
      '/api/v1/docs'
    );
  });
});
