import { useState } from 'react';
import { ApiError } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { clearSocketAuthNotice, useSocketAuthNotice } from '../hooks/useTicketSocket.js';

function authError(error) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Invalid email or password.';
    if (error.status === 409) return 'An account with this email already exists.';
    if (error.status === 422) return 'Check the information you entered and try again.';
  }
  return 'Unable to complete your request. Please try again.';
}

export default function AuthView() {
  const { login, register } = useAuth();
  const socketAuthNotice = useSocketAuthNotice();
  const [registering, setRegistering] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  function changeMode() {
    clearSocketAuthNotice();
    setRegistering((value) => !value);
    setPassword('');
    setError('');
    setNotice('');
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    clearSocketAuthNotice();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const credentials = { email: email.trim(), password };
      if (registering) {
        await register({ ...credentials, full_name: name.trim() });
        setRegistering(false);
        setPassword('');
        setNotice('Account created. Sign in with your new credentials.');
      } else {
        await login(credentials);
      }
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
        <h2 id="auth-heading">{registering ? 'Create an account' : 'Welcome back'}</h2>
        <p className="muted">{registering ? 'Register as an employee to submit support requests.' : 'Sign in to access your support workspace.'}</p>
        <form className="form-stack" onSubmit={submit}>
          {socketAuthNotice && <p className="notice warning" role="alert">{socketAuthNotice}</p>}
          {registering && (
            <label>Full name
              <input autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} required />
            </label>
          )}
          <label>Email address
            <input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
          </label>
          <label>Password
            <input type="password" autoComplete={registering ? 'new-password' : 'current-password'} value={password} onChange={(event) => setPassword(event.target.value)} required />
          </label>
          {error && <p className="notice error" role="alert">{error}</p>}
          {notice && <p className="notice success" role="status">{notice}</p>}
          <button type="submit" disabled={busy}>{busy ? 'Please wait…' : registering ? 'Create account' : 'Sign in'}</button>
        </form>
        <div className="auth-switch">
          <span>{registering ? 'Already have an account?' : 'New to the workspace?'}</span>
          <button type="button" className="text-button" disabled={busy} onClick={changeMode}>{registering ? 'Sign in' : 'Register'}</button>
        </div>
        {import.meta.env.DEV && <p className="dev-hint">Local development: sign in using your seeded ADMIN, SUPPORT or EMPLOYEE account.</p>}
      </section>
    </main>
  );
}
