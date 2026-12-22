const SLA_LABELS = {
  ON_TRACK: 'On track',
  AT_RISK: 'At risk',
  BREACHED: 'Breached',
  MET: 'Met',
  MET_LATE: 'Met late',
};

function formatDuration(hours) {
  const minutes = Math.ceil(Math.abs(hours) * 60);
  const wholeHours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  return [wholeHours ? `${wholeHours}h` : '', remainder ? `${remainder}m` : ''].filter(Boolean).join(' ') || '0m';
}

function timingLabel(sla) {
  const remaining = sla.remaining_hours;
  if (!Number.isFinite(remaining)) return 'Timing unavailable';
  if (sla.sla_status === 'MET') {
    return remaining === 0 ? 'Met at deadline' : `${formatDuration(remaining)} to spare`;
  }
  if (sla.sla_status === 'MET_LATE') return `${formatDuration(remaining)} late`;
  if (remaining < 0) return `${formatDuration(remaining)} overdue`;
  return remaining === 0 ? 'Due now' : `${formatDuration(remaining)} remaining`;
}

export default function SlaBadge({ sla }) {
  const label = SLA_LABELS[sla?.sla_status];
  if (!label) return <span className="muted">SLA unavailable</span>;
  const due = new Date(sla.due_at);
  return (
    <span style={{ display: 'inline-grid', justifyItems: 'start', gap: 4 }}>
      <span className={`ticket-badge ${sla.sla_status.toLowerCase()}`}>{label}</span>
      <small className="muted" style={{ margin: 0, whiteSpace: 'nowrap' }}>{timingLabel(sla)}</small>
      {sla.due_at && !Number.isNaN(due.getTime()) && (
        <small className="muted" style={{ margin: 0, fontSize: '.72rem' }}>Due {due.toLocaleString()}</small>
      )}
    </span>
  );
}
