import { useState } from 'react';
import { useAuth } from '../context/AuthContext.jsx';
import AssetsView from './AssetsView.jsx';
import HolidaysView from './HolidaysView.jsx';
import ReportsView from './ReportsView.jsx';
import { clearSocketAuthNotice } from '../hooks/useTicketSocket.js';

const connectionLabels = {
  connected: 'Live updates connected',
  connecting: 'Connecting live updates…',
  reconnecting: 'Reconnecting…',
  disconnected: 'Live updates offline',
  auth_expired: 'Session expired · sign in again',
};

export default function AppShell({ connectionState, onReconnect, liveNotice, children }) {
  const { user, logout } = useAuth();
  const [section, setSection] = useState('Tickets');
  const [visited, setVisited] = useState([]);
  const sections = ['Tickets', 'Assets', 'Holidays'];
  const canViewReports = user.role === 'ADMIN' || user.role === 'SUPPORT';
  if (canViewReports) sections.push('Reports');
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
          <span role="status" className={`connection ${connectionState === 'auth_expired' ? 'auth-required' : connectionState}`}><span className="status-dot" />{connectionLabels[connectionState] || 'Live updates offline'}</span>
          {connectionState === 'disconnected' && (
            <button type="button" className="secondary header-logout" onClick={onReconnect}>Reconnect</button>
          )}
          <div className="account-badge">
            <span className="avatar" aria-hidden="true">{initials}</span>
            <div><strong>{user.full_name}</strong><small>{user.role}</small></div>
          </div>
          <button type="button" className="secondary header-logout" onClick={() => { clearSocketAuthNotice(); logout(); }}>Sign out</button>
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
        {canViewReports && visited.includes('Reports') && <div hidden={activeSection !== 'Reports'}><ReportsView /></div>}
        {activeSection === 'Admin' && (
          <section className="panel empty-panel">
            <h1>{activeSection}</h1>
            <p className="muted">User management is planned for Step 5.4.</p>
            <button type="button" onClick={() => setSection('Tickets')}>Back to tickets</button>
          </section>
        )}
      </main>
      <div role="status" aria-live="polite" aria-atomic="true"
        style={{ position: 'fixed', bottom: 16, right: 16, maxWidth: 'min(360px, calc(100vw - 32px))', zIndex: 10, pointerEvents: 'none' }}>
        {liveNotice && <p className="notice success" style={{ boxShadow: '0 4px 18px #17374722' }}>{liveNotice}</p>}
      </div>
    </div>
  );
}
