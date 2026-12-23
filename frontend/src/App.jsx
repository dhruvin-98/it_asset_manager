import { AuthProvider, useAuth } from './context/AuthContext.jsx';
import { useEffect, useState } from 'react';
import AuthView from './components/AuthView.jsx';
import TicketQueueView from './components/TicketQueueView.jsx';

// Keep the step's styles in the app entry point to respect the scoped file list.
const appStyles = `
  .auth-screen, .workspace { --ink: #182b3b; --muted: #536979; --line: #dde5eb; --accent: #164e63; }
  .muted { color: var(--muted, #536979); font-size: .9rem; line-height: 1.5; }
  .auth-screen { min-height: 100vh; display: grid; grid-template-columns: minmax(280px, .95fr) minmax(360px, 1.05fr); background: #fff; }
  .auth-brand { display: flex; flex-direction: column; justify-content: center; padding: clamp(32px, 8vw, 112px); background: #173747; color: #f4f9fc; }
  .product-mark { display: grid; place-items: center; width: 52px; height: 52px; border-radius: 11px; font-size: 1.25rem; font-weight: 800; background: #d8f2ef; color: #164e63; }
  .product-mark.small { width: 38px; height: 38px; border-radius: 8px; font-size: .95rem; flex-shrink: 0; }
  .auth-brand h1 { font-size: clamp(2rem, 4vw, 3.5rem); margin: 30px 0 16px; line-height: 1.12; }
  .auth-brand p { max-width: 360px; color: #c4d8e2; line-height: 1.65; }
  .auth-form-panel { width: min(100%, 470px); padding: 48px 32px; margin: auto; }
  .auth-form-panel h2 { font-size: 2rem; letter-spacing: -.045em; margin: 0 0 12px; }
  .form-stack { display: grid; gap: 18px; margin-top: 28px; }
  .form-stack label, .filter-bar label { display: flex; flex-direction: column; gap: 7px; font-weight: 650; font-size: .84rem; color: var(--ink); }
  .form-stack input, .form-stack textarea, .form-stack select, .filter-bar select, .filter-bar input {
    width: 100%; min-width: 0; border: 1px solid #c8d5df; border-radius: 7px; background: #fff; padding: 11px 12px; color: var(--ink); font: inherit; font-weight: 400;
  }
  .form-stack textarea { resize: vertical; }
  .form-stack input:focus, .form-stack textarea:focus, .filter-bar input:focus, select:focus { outline: 2px solid #5c9bb1; outline-offset: 1px; }
  .form-stack button[type="submit"] { min-height: 45px; }
  .auth-switch { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 7px; margin-top: 24px; font-size: .9rem; color: var(--muted); }
  .text-button { background: transparent; color: var(--accent, #164e63); padding: 6px 4px; text-decoration: underline; text-underline-offset: 3px; }
  .text-button:hover:not(:disabled) { background: #e9f3f5; color: #15465b; }
  .notice { margin: 0; padding: 12px 14px; border-radius: 7px; font-size: .88rem; line-height: 1.45; }
  .notice.error { background: #fff0f0; color: #982b32; border: 1px solid #f2c5c8; }
  .notice.success { background: #e8f6ee; color: #14663f; border: 1px solid #bde0cc; }
  .notice.warning { background: #fff5dd; color: #795006; border: 1px solid #ecd69d; }
  .dev-hint { margin-top: 28px; padding-top: 18px; border-top: 1px solid var(--line); color: var(--muted); font-size: .8rem; line-height: 1.5; }
  .workspace { min-height: 100vh; }
  .workspace-header { min-height: 77px; padding: 16px clamp(20px, 4vw, 64px); display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 18px; background: #173747; color: #fff; }
  .workspace-identity { display: flex; align-items: center; gap: 12px; font-weight: 700; font-size: 1.05rem; letter-spacing: -.02em; }
  .account-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 18px; }
  .connection { display: inline-flex; align-items: center; gap: 7px; font-size: .8rem; font-weight: 600; color: #c7d6df; white-space: nowrap; }
  .connection.connected { color: #9ce2bc; }
  .connection.connecting, .connection.reconnecting { color: #fbd38d; }
  .connection.auth-required { color: #ffb5b5; }
  .account-badge { display: flex; align-items: center; gap: 9px; max-width: 230px; }
  .avatar { display: grid; place-items: center; width: 35px; height: 35px; border-radius: 50%; background: #365a6a; color: #fff; font-size: .82rem; font-weight: 700; flex-shrink: 0; }
  .account-badge strong { display: block; max-width: 170px; font-size: .85rem; overflow-wrap: anywhere; }
  .account-badge small { display: block; color: #c1d1da; font-size: .7rem; margin-top: 3px; }
  .secondary { background: #fff; color: #36556a; border: 1px solid #c9d6df; padding: 9px 13px; white-space: nowrap; }
  .secondary:hover:not(:disabled) { background: #eef4f7; }
  .header-logout { background: transparent; color: #fff; border-color: #587687; }
  .header-logout:hover:not(:disabled) { background: #294d5f; }
  .workspace-nav { display: flex; align-items: stretch; gap: 24px; padding: 0 clamp(20px, 4vw, 64px); background: #fff; border-bottom: 1px solid var(--line); overflow-x: auto; }
  .workspace-nav button { border-radius: 0; color: var(--muted); background: transparent; border-bottom: 3px solid transparent; padding: 16px 3px 13px; font-weight: 650; }
  .workspace-nav button:hover:not(:disabled) { background: transparent; color: #153e50; }
  .workspace-nav button.active { border-bottom-color: #17627b; color: #164e63; }
  .workspace-main { max-width: 1536px; margin: auto; padding: 32px clamp(16px, 4vw, 64px) 56px; }
  .queue-heading { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px; margin-bottom: 24px; }
  .queue-heading h1, .empty-panel h1 { font-size: clamp(1.7rem, 3vw, 2.4rem); margin: 0; letter-spacing: -.04em; }
  .queue-heading p { margin: 7px 0 0; }
  .panel { min-width: 0; border: 1px solid var(--line); border-radius: 12px; background: #fff; box-shadow: 0 4px 15px #17374706; }
  .queue-layout { display: grid; grid-template-columns: minmax(0, 1fr); gap: 20px; align-items: start; }
  .queue-layout.with-panel { grid-template-columns: minmax(0, 1fr) minmax(300px, 370px); }
  .queue-panel { overflow: hidden; }
  .filter-bar { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)) auto; align-items: end; gap: 12px; padding: 20px; border-bottom: 1px solid var(--line); }
  .filter-bar select { padding: 9px 10px; }
  .asset-filters { grid-template-columns: repeat(2, minmax(0, 1fr)) auto; }
  .holiday-filters { grid-template-columns: minmax(100px, 160px) minmax(110px, 160px) auto; justify-content: start; }
  .holiday-filters input { padding: 9px 10px; }
  .queue-toolbar { display: flex; justify-content: space-between; align-items: center; padding: 13px 20px; min-height: 51px; }
  .queue-panel > .notice { margin: 12px 20px; }
  .table-scroll { overflow-x: auto; }
  .ticket-table { width: 100%; border-collapse: collapse; font-size: .85rem; }
  .ticket-table th { color: var(--muted); background: #f5f8fa; font-size: .73rem; letter-spacing: .025em; font-weight: 700; padding: 12px 16px; text-align: left; white-space: nowrap; }
  .ticket-table td { padding: 16px; border-top: 1px solid #e8eef2; vertical-align: middle; }
  .ticket-table td:first-child { min-width: 150px; }
  .ticket-table td .muted { display: block; font-size: .75rem; margin-top: 5px; }
  .ticket-table tr.selected { background: #eef6f8; }
  .ticket-link { background: transparent; color: #13566c; padding: 0; text-align: left; font-weight: 700; overflow-wrap: anywhere; }
  .ticket-link:hover:not(:disabled) { background: transparent; color: #103e50; text-decoration: underline; }
  .ticket-badge { display: inline-block; border-radius: 5px; padding: 5px 8px; font-size: .74rem; font-weight: 650; white-space: nowrap; background: #edf1f5; color: #455968; }
  .ticket-badge.open, .ticket-badge.medium { background: #e7eefc; color: #2e5081; }
  .ticket-badge.in_progress, .ticket-badge.high, .ticket-badge.at_risk { background: #fff2d6; color: #835405; }
  .ticket-badge.resolved, .ticket-badge.on_track, .ticket-badge.met { background: #e3f3e9; color: #25623e; }
  .ticket-badge.critical, .ticket-badge.breached, .ticket-badge.met_late { background: #fce6e6; color: #9a3038; }
  .ticket-badge.asset-available { background: #e3f3e9; color: #25623e; }
  .ticket-badge.asset-assigned { background: #e7eefc; color: #2e5081; }
  .ticket-badge.asset-maintenance { background: #fff2d6; color: #835405; }
  .ticket-badge.asset-retired { background: #edf1f5; color: #455968; }
  .queue-empty { padding: 55px 24px; text-align: center; border-top: 1px solid var(--line); }
  .queue-empty h3 { font-size: 1.05rem; margin: 0; }
  .pagination { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 15px 20px; border-top: 1px solid var(--line); font-size: .83rem; color: var(--muted); }
  .pagination button:disabled { cursor: default; }
  .ticket-panel, .empty-panel { padding: 22px; }
  .panel-heading { display: flex; justify-content: space-between; align-items: center; gap: 12px; border-bottom: 1px solid var(--line); padding-bottom: 16px; }
  .panel-heading h2 { margin: 0; font-size: 1.15rem; }
  .ticket-panel .form-stack { margin-top: 19px; }
  .ticket-panel .notice { margin: 12px 0; }
  .inventory-notice { margin-bottom: 18px; }
  .action-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .asset-actions { margin: 18px 0; }
  .asset-form { padding: 16px 0; border-top: 1px solid var(--line); }
  .form-section-title { margin: 0 0 4px; font-size: 1rem; }
  .asset-specs { display: grid; gap: 10px; margin: 12px 0 20px; }
  .asset-specs div { display: grid; grid-template-columns: minmax(90px, .85fr) minmax(0, 1.15fr); gap: 10px; align-items: baseline; }
  .asset-specs dd, .assignment-dates dd { margin: 0; font-size: .82rem; overflow-wrap: anywhere; }
  .assignment-dates { display: grid; gap: 8px; margin: 12px 0 0; }
  .assignment-dates div { display: grid; grid-template-columns: 82px minmax(0, 1fr); gap: 8px; }
  .assignment-dates dt { font-size: .74rem; }
  .holiday-status { display: flex; flex-wrap: wrap; align-items: baseline; gap: 7px 14px; }
  .holiday-date { min-width: 145px; white-space: nowrap; color: #36556a; }
  .holiday-table td:first-child { min-width: 145px; }
  .ticket-title { margin: 20px 0 13px; font-size: 1.2rem; overflow-wrap: anywhere; }
  .badge-row { display: flex; flex-wrap: wrap; gap: 6px; }
  .ticket-description, .comment-list p { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .9rem; line-height: 1.65; }
  .ticket-metadata { display: grid; grid-template-columns: 1fr 1fr; gap: 15px 12px; padding: 16px 0; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
  .ticket-metadata dt { font-size: .73rem; }
  .ticket-metadata dd { font-size: .85rem; margin: 5px 0 0; font-weight: 600; }
  .comments-heading, .comment-meta { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
  .comments-heading h3 { margin: 10px 0; font-size: 1rem; }
  .comment-list { list-style: none; padding: 0; margin: 8px 0 0; display: grid; gap: 10px; }
  .comment-list li { padding: 12px; border-radius: 8px; background: #f5f8fa; font-size: .8rem; }
  .comment-list p { margin: 8px 0; }
  .empty-panel { text-align: center; padding: 52px 20px; }
  .reports-view { display: grid; gap: 20px; }
  .reports-view .queue-heading { margin-bottom: 0; }
  .report-actions { gap: 10px; }
  .report-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr)); gap: 16px; margin: 0; }
  .report-kpi { padding: 20px; border-top: 3px solid #17627b; }
  .report-kpi dt { color: var(--muted); font-size: .85rem; font-weight: 650; }
  .report-kpi dd { margin: 8px 0 0; color: var(--ink); font-size: 2rem; font-weight: 750; letter-spacing: -.04em; font-variant-numeric: tabular-nums; }
  .report-empty { margin-top: 16px; color: var(--muted); border: 1px solid var(--line); background: #f5f8fa; }
  .report-section { margin-top: 28px; }
  .report-section h2 { margin: 0 0 14px; font-size: 1.25rem; letter-spacing: -.025em; }
  .report-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
  .report-breakdown { padding: 20px; }
  .report-breakdown h3 { margin: 0 0 18px; font-size: 1rem; }
  .report-bars { list-style: none; padding: 0; margin: 0; display: grid; gap: 13px; }
  .report-bar-label { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; font-size: .82rem; color: var(--muted); }
  .report-bar-label strong { color: var(--ink); font-variant-numeric: tabular-nums; }
  .report-bar-track { margin-top: 6px; height: 9px; border-radius: 5px; background: #e9eff3; overflow: hidden; }
  .report-bar-fill { height: 100%; border-radius: inherit; background: #267b91; }
  .report-bar-fill.sla.on_track, .report-bar-fill.sla.met { background: #2b8a5a; }
  .report-bar-fill.sla.at_risk, .report-bar-fill.priority.high { background: #ad7518; }
  .report-bar-fill.sla.breached, .report-bar-fill.sla.met_late, .report-bar-fill.priority.critical { background: #bc4651; }
  .admin-filters { grid-template-columns: minmax(180px, 1.35fr) minmax(115px, .75fr) minmax(115px, .75fr) auto; }
  .admin-filters .action-row { justify-content: flex-end; }
  .admin-filters input[type="search"] { padding: 9px 10px; }
  .admin-table td:first-child { min-width: 220px; overflow-wrap: anywhere; }
  .admin-table select { width: 100%; min-width: 125px; border: 1px solid #c8d5df; border-radius: 7px; background: #fff; padding: 9px 10px; color: var(--ink); font: inherit; }
  .admin-table select:disabled { background: #f5f7f9; color: var(--muted); }
  .admin-you { margin-left: 8px; color: var(--muted); font-size: .72rem; font-weight: 600; }
  .admin-danger { color: #982b32; border-color: #e6c5c8; }
  .admin-danger:hover:not(:disabled) { background: #fff0f0; }
  .admin-danger-button { background: #982b32; }
  .admin-danger-button:hover:not(:disabled) { background: #7c242a; }
  .admin-table .admin-confirmation-row td { padding: 0 16px 15px; border-top: 0; }
  .admin-confirmation { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; border: 1px solid #ecd69d; background: #fff8e8; border-radius: 8px; padding: 16px; }
  .admin-confirmation p { margin: 5px 0 0; color: #795006; line-height: 1.4; }
  @media (max-width: 1050px) { .queue-layout.with-panel { grid-template-columns: minmax(0, 1fr); } }
  @media (max-width: 760px) {
    .admin-filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .admin-filters label:first-child, .admin-filters .action-row { grid-column: 1 / -1; }
    .admin-filters .action-row { justify-content: flex-start; }
    .report-grid { grid-template-columns: minmax(0, 1fr); }
    .report-actions button { flex: 1 1 auto; }
    .auth-screen { grid-template-columns: 1fr; }
    .auth-brand { padding: 30px 24px; }
    .auth-brand h1 { margin: 15px 0 6px; font-size: 1.85rem; }
    .auth-brand p { margin: 5px 0 0; }
    .auth-form-panel { padding: 35px 24px; }
    .filter-bar { grid-template-columns: repeat(2, minmax(0, 1fr)); padding: 16px; }
    .holiday-filters { justify-content: stretch; }
    .workspace-header { padding: 14px 18px; }
    .account-controls { gap: 12px; }
    .workspace-main { padding-top: 24px; }
  }
`;

function AppContent() {
  const { token, user, isAuthenticated, isLoading } = useAuth();
  const [hydrating, setHydrating] = useState(Boolean(token && isLoading));

  useEffect(() => {
    if (!isLoading || !token || isAuthenticated) setHydrating(false);
  }, [token, isLoading, isAuthenticated]);

  if (hydrating && isLoading && token && !isAuthenticated) {
    return <main className="page" role="status">Checking your session…</main>;
  }

  return isAuthenticated ? <TicketQueueView key={user.id} /> : <AuthView />;
}

export default function App() {
  return (
    <AuthProvider>
      <style>{appStyles}</style>
      <AppContent />
    </AuthProvider>
  );
}
