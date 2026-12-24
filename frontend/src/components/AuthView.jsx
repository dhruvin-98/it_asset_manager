import { useState } from 'react';
import { ApiError } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { clearSocketAuthNotice, useSocketAuthNotice } from '../hooks/useTicketSocket.js';

function authError(error) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Invalid email or password.';
    if (error.status === 422) return 'Check the information you entered and try again.';
  }
  return 'Unable to complete your request. Please try again.';
}

export default function AuthView() {
  const { login } = useAuth();
  const socketAuthNotice = useSocketAuthNotice();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    clearSocketAuthNotice();
    setBusy(true);
    setError('');
    try {
      await login({ email: email.trim(), password });
    } catch (failure) {
      setError(authError(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-screen">
      <section className="auth-brand">
        <div className="product-mark" aria-hidden="true">IT</div>
        <h1>IT Asset &amp;<br />Support Management</h1>
        <p>Submit support requests, follow their progress and manage workplace IT from one place.</p>
      </section>
      <section className="auth-form-panel" aria-labelledby="auth-heading">
        <h2 id="auth-heading">Welcome back</h2>
        <p className="muted">Sign in to access your support workspace.</p>
        <form className="form-stack" onSubmit={submit}>
          {socketAuthNotice && <p className="notice warning" role="alert">{socketAuthNotice}</p>}
          <label>Email address
            <input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
          </label>
          <label>Password
            <input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
          </label>
          {error && <p className="notice error" role="alert">{error}</p>}
          <button type="submit" disabled={busy}>{busy ? 'Please wait…' : 'Sign in'}</button>
        </form>
        <p className="muted">Need an account? Contact your administrator.</p>
        {import.meta.env.DEV && <p className="dev-hint">Local development: sign in using your seeded ADMIN, SUPPORT or EMPLOYEE account.</p>}
      </section>
    </main>
  );
}
