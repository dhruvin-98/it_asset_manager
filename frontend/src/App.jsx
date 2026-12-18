import { useCallback, useEffect, useState } from 'react';

const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');

export default function App() {
  const [health, setHealth] = useState(null);
  const [status, setStatus] = useState('checking');

  const checkHealth = useCallback(async () => {
    setStatus('checking');
    setHealth(null);

    try {
      const response = await fetch(`${API_URL}/health`, {
        cache: 'no-store',
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) {
        throw new Error('Health check failed');
      }

      const data = await response.json();
      if (data.status !== 'ok' || data.database !== 'connected' || !['DEV', 'QA', 'PROD'].includes(data.env)) {
        throw new Error('Unexpected health response');
      }

      setHealth(data);
      setStatus('ready');
    } catch {
      setStatus('error');
    }
  }, []);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  const statusLabels = {
    checking: 'Checking connection',
    ready: 'All systems operational',
    error: 'Backend unavailable',
  };

  return (
    <main className="page">
      <header className="page-header">
        <p className="eyebrow">System health</p>
        <span className="environment" aria-label="Active environment">
          {health?.env ?? 'Environment unknown'}
        </span>
      </header>

      <h1>IT Asset &amp; Support Ticket Management</h1>
      <section className="status-card" aria-labelledby="health-title" aria-live="polite" aria-busy={status === 'checking'}>
        <div className="card-heading">
          <div>
            <h2 id="health-title">Backend health</h2>
            <span className={`status-indicator ${status}`}>
              <span className="status-dot" aria-hidden="true" />
              {statusLabels[status]}
            </span>
          </div>
          <button type="button" onClick={checkHealth} disabled={status === 'checking'}>
            {status === 'checking' ? 'Checking...' : 'Check Backend Health'}
          </button>
        </div>

        {health && (
          <dl className="details">
            <div><dt>API status</dt><dd>{health.status}</dd></div>
            <div><dt>Database</dt><dd>{health.database}</dd></div>
            <div><dt>Environment</dt><dd>{health.env}</dd></div>
          </dl>
        )}
        {status === 'checking' && <p className="state-message">Checking API and database availability.</p>}
        {status === 'error' && <p className="state-message error-message">Unable to connect to the backend. Please try again.</p>}
      </section>
    </main>
  );
}
