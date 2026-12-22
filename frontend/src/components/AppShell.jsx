import { useState } from 'react';
import { useAuth } from '../context/AuthContext.jsx';

const connectionLabels = {
  connected: 'Live updates',
  connecting: 'Connecting',
  reconnecting: 'Reconnecting',
  disconnected: 'Live updates offline',
  'auth-required': 'Sign-in required',
};

export default function AppShell({ connectionState, children }) {
  const { user, logout } = useAuth();
  const [section, setSection] = useState('Tickets');
  const sections = ['Tickets', 'Assets', 'Holidays'];
  if (user.role === 'ADMIN') sections.push('Admin');
  const activeSection = sections.includes(section) ? section : 'Tickets';
  const initials = user.full_name.trim().split(/\s+/).slice(0, 2).map((name) => name[0]).join('').toUpperCase();

  return (
    <div className="workspace">
      <header className="workspace-header">
        <div className="workspace-identity">
          <span className="product-mark small" aria-hidden="true">IT</span>
          <span>IT Asset &amp; Support</span>
        </div>
        <div className="account-controls">
          <span role="status" className={`connection ${connectionState}`}><span className="status-dot" />{connectionLabels[connectionState] || 'Live updates offline'}</span>
          <div className="account-badge">
            <span className="avatar" aria-hidden="true">{initials}</span>
            <div><strong>{user.full_name}</strong><small>{user.role}</small></div>
          </div>
          <button type="button" className="secondary header-logout" onClick={logout}>Sign out</button>
        </div>
      </header>
      <nav className="workspace-nav" aria-label="Workspace navigation">
        {sections.map((name) => (
          <button type="button" key={name} aria-current={name === activeSection ? 'page' : undefined}
            className={name === activeSection ? 'active' : ''} onClick={() => setSection(name)}>
            {name}
          </button>
        ))}
      </nav>
      <main className="workspace-main">
        {activeSection === 'Tickets' ? children : (
          <section className="panel empty-panel">
            <h1>{activeSection}</h1>
            <p className="muted">This section is coming in a later step.</p>
            <button type="button" onClick={() => setSection('Tickets')}>Back to tickets</button>
          </section>
        )}
      </main>
    </div>
  );
}
