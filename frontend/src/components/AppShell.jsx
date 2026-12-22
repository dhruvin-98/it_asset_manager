import { useState } from 'react';
import { useAuth } from '../context/AuthContext.jsx';
import AssetsView from './AssetsView.jsx';
import HolidaysView from './HolidaysView.jsx';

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
  const [visited, setVisited] = useState([]);
  const sections = ['Tickets', 'Assets', 'Holidays'];
  if (user.role === 'ADMIN') sections.push('Admin');
  const activeSection = sections.includes(section) ? section : 'Tickets';
  const initials = user.full_name.trim().split(/\s+/).slice(0, 2).map((name) => name[0]).join('').toUpperCase();

  function navigate(name) {
    setSection(name);
    setVisited((previous) => previous.includes(name) ? previous : [...previous, name]);
  }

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
            className={name === activeSection ? 'active' : ''} onClick={() => navigate(name)}>
            {name}
          </button>
        ))}
      </nav>
      <main className="workspace-main">
        <div hidden={activeSection !== 'Tickets'}>{children}</div>
        {visited.includes('Assets') && <div hidden={activeSection !== 'Assets'}><AssetsView /></div>}
        {visited.includes('Holidays') && <div hidden={activeSection !== 'Holidays'}><HolidaysView /></div>}
        {activeSection === 'Admin' && (
          <section className="panel empty-panel">
            <h1>{activeSection}</h1>
            <p className="muted">User management is planned for Day 5.</p>
            <button type="button" onClick={() => setSection('Tickets')}>Back to tickets</button>
          </section>
        )}
      </main>
    </div>
  );
}
