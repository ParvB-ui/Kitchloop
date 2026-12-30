import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';

function serve(status: number, body: unknown) {
  const sent: [string, unknown][] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    sent.push([url, JSON.parse(String(init?.body))]);
    return { ok: status < 400, status, json: async () => body };
  }));
  return sent;
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear(); window.history.replaceState(null, '', '/'); });

describe('password reset', () => {
  it('asks for a link without needing a password', async () => {
    const sent = serve(202, { message: 'A reset link is on its way.' });
    const user = userEvent.setup();
    render(<App/>);
    await user.click(screen.getByRole('button', { name: 'Forgot your password?' }));
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument();
    await user.type(screen.getByLabelText('Email'), 'cook@example.test');
    await user.click(screen.getByRole('button', { name: 'Email me a link' }));
    expect(await screen.findByRole('status')).toHaveTextContent('A reset link is on its way.');
    expect(sent).toEqual([['/api/auth/forgot-password', { email: 'cook@example.test' }]]);
  });

  it('opens from the emailed link, saves, then returns to sign in', async () => {
    const sent = serve(200, { message: 'Password changed. Sign in with your new one.' });
    sessionStorage.setItem('kitchloop-token', 'someone-signed-in');
    window.history.replaceState(null, '', '/#reset=3.99.abc');
    const user = userEvent.setup();
    render(<App/>);
    expect(window.location.hash).toBe('');
    await user.type(screen.getByLabelText('New password'), 'a-brand-new-password');
    await user.click(screen.getByRole('button', { name: 'Save new password' }));
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Password changed.');
    expect(sent).toEqual([['/api/auth/reset-password', { token: '3.99.abc', password: 'a-brand-new-password' }]]);
  });

  it('explains an expired link and offers a new one', async () => {
    serve(400, { detail: 'This reset link has expired or was already used. Ask for a new one.' });
    window.history.replaceState(null, '', '/#reset=3.1.abc');
    const user = userEvent.setup();
    render(<App/>);
    await user.type(screen.getByLabelText('New password'), 'a-brand-new-password');
    await user.click(screen.getByRole('button', { name: 'Save new password' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('expired');
    await user.click(screen.getByRole('button', { name: 'Get a new link' }));
    expect(screen.getByLabelText('Email')).toBeInTheDocument();
  });
});
