import { useEffect, useRef, useState } from 'react';
import { ApiError, reportsApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';

/** @typedef {Record<string, number>} Counts */
/** @typedef {{tickets: {total: number, by_status: Counts, by_priority: Counts, by_category: Counts,
 * by_sla_status: Counts}, assets: {total: number, by_category: Counts, by_status: Counts}}} ReportSummary */

const numberFormat = new Intl.NumberFormat();

function categoryLabel(value) {
  return value.toLowerCase().replace(/_/g, ' ').replace(/^\w/, (letter) => letter.toUpperCase());
}

function reportError(failure, fallback) {
  if (failure instanceof ApiError) {
    if (failure.status === 401) return 'Your session has expired. Please sign in again.';
    if (failure.status === 403) return 'Reports access is restricted to administrators and support staff.';
  }
  return fallback;
}

/** @param {{title: string, counts: Counts, total: number, tone?: string}} props */
function Breakdown({ title, counts, total, tone = 'default' }) {
  return (
    <section className="panel report-breakdown">
      <h3>{title}</h3>
      <ul className="report-bars">
        {Object.entries(counts).map(([category, count]) => (
          <li key={category}>
            <div className="report-bar-label"><span>{categoryLabel(category)}</span><strong>{numberFormat.format(count)}</strong></div>
            <div className="report-bar-track" aria-hidden="true">
              <div className={`report-bar-fill ${tone} ${category.toLowerCase()}`}
                style={{ width: `${total ? (count / total) * 100 : 0}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** @param {{summary: ReportSummary}} props */
function ReportContent({ summary }) {
  const { tickets, assets } = summary;
  const kpis = [
    { label: 'Total tickets', value: tickets.total },
    { label: 'Active tickets', value: tickets.by_status.OPEN + tickets.by_status.IN_PROGRESS },
    { label: 'SLA breached', value: tickets.by_sla_status.BREACHED },
    { label: 'Total assets', value: assets.total },
  ];

  return (
    <>
      <dl className="report-kpis">
        {kpis.map(({ label, value }) => (
          <div key={label} className="panel report-kpi">
            <dt>{label}</dt><dd>{numberFormat.format(value)}</dd>
          </div>
        ))}
      </dl>
      {tickets.total === 0 && assets.total === 0 && (
        <p className="notice report-empty" role="status">No tickets or assets recorded yet. Analytics will populate when records are added.</p>
      )}
      <section className="report-section">
        <h2>Ticket analytics</h2>
        <div className="report-grid">
          <Breakdown title="By status" counts={tickets.by_status} total={tickets.total} />
          <Breakdown title="By priority" counts={tickets.by_priority} total={tickets.total} tone="priority" />
          <Breakdown title="By category" counts={tickets.by_category} total={tickets.total} />
          <Breakdown title="SLA distribution" counts={tickets.by_sla_status} total={tickets.total} tone="sla" />
        </div>
      </section>
      <section className="report-section">
        <h2>Asset analytics</h2>
        <div className="report-grid">
          <Breakdown title="By category" counts={assets.by_category} total={assets.total} />
          <Breakdown title="By status" counts={assets.by_status} total={assets.total} />
        </div>
      </section>
    </>
  );
}

function ReportsDashboard() {
  const { token } = useAuth();
  const [summary, setSummary] = useState(/** @type {ReportSummary | null} */ (null));
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [exportError, setExportError] = useState('');
  const [exporting, setExporting] = useState('');
  const downloadController = useRef(/** @type {AbortController | null} */ (null));

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setSummary(null);
    setError('');
    setExportError('');
    reportsApi.summary({ signal: controller.signal, accessToken: token })
      .then((result) => {
        if (!result?.tickets || !result?.assets) throw new Error('Invalid report response.');
        if (!controller.signal.aborted) setSummary(result);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(reportError(failure, 'Unable to load reports. Please try again.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refresh, token]);

  useEffect(() => {
    setExporting('');
    return () => {
      downloadController.current?.abort();
      downloadController.current = null;
    };
  }, [token]);

  async function exportReport(kind) {
    if (downloadController.current) return;
    const controller = new AbortController();
    downloadController.current = controller;
    setExporting(kind);
    setExportError('');
    try {
      const download = kind === 'tickets' ? reportsApi.exportTickets : reportsApi.exportAssets;
      await download(controller.signal);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setExportError(reportError(failure, `Unable to export ${kind}. Please try again.`));
        if (failure instanceof ApiError && failure.status === 403) setSummary(null);
      }
    } finally {
      if (downloadController.current === controller) {
        downloadController.current = null;
        if (!controller.signal.aborted) setExporting('');
      }
    }
  }

  return (
    <div className="reports-view">
      <div className="queue-heading">
        <div><h1>Reports &amp; analytics</h1><p className="muted">Ticket performance, SLA outcomes and asset inventory.</p></div>
        <div className="action-row report-actions">
          <button type="button" className="secondary" disabled={loading || Boolean(exporting)}
            onClick={() => setRefresh((previous) => previous + 1)}>Refresh</button>
          <button type="button" disabled={!summary || loading || Boolean(exporting)} onClick={() => exportReport('tickets')}>
            {exporting === 'tickets' ? 'Exporting tickets…' : 'Export Tickets CSV'}
          </button>
          <button type="button" disabled={!summary || loading || Boolean(exporting)} onClick={() => exportReport('assets')}>
            {exporting === 'assets' ? 'Exporting assets…' : 'Export Assets CSV'}
          </button>
        </div>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      {exportError && <p className="notice error" role="alert">{exportError}</p>}
      <div aria-busy={loading}>
        {loading && <div className="panel empty-panel" role="status">Loading reports…</div>}
        {!loading && summary && <ReportContent summary={summary} />}
      </div>
    </div>
  );
}

export default function ReportsView() {
  const { user } = useAuth();
  if (user?.role !== 'ADMIN' && user?.role !== 'SUPPORT') {
    return (
      <section className="panel empty-panel">
        <h1>Reports access restricted</h1>
        <p className="muted">Reports are available to administrators and support staff.</p>
      </section>
    );
  }
  return <ReportsDashboard />;
}
