import { useEffect, useRef, useState } from 'react';
import { ApiError, ticketsApi, usersApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useTicketSocket } from '../hooks/useTicketSocket.js';
import AppShell from './AppShell.jsx';
import SlaBadge from './SlaBadge.jsx';

const STATUSES = ['OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'];
const PRIORITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'];
const CATEGORIES = ['HARDWARE', 'SOFTWARE', 'NETWORK', 'ACCESS', 'OTHER'];
const PAGE_SIZE = 20;
const EMPTY_FILTERS = { status: '', priority: '', category: '' };
const STATUS_TRANSITIONS = {
  OPEN: ['IN_PROGRESS', 'CLOSED'],
  IN_PROGRESS: ['RESOLVED'],
  RESOLVED: ['IN_PROGRESS', 'CLOSED'],
  CLOSED: [],
};
const EVENT_LABELS = {
  'ticket.created': 'New ticket created',
  'ticket.status_changed': 'Status updated',
  'ticket.assigned': 'Assignment updated',
  'ticket.priority_changed': 'Priority updated',
  'ticket.comment_added': 'New comment',
};

const labelFor = (value) => value ? value.replaceAll('_', ' ').toLowerCase().replace(/^./, (letter) => letter.toUpperCase()) : '—';
const dateFor = (value) => value ? new Date(value).toLocaleString() : '—';

function ticketError(error, mutation = false) {
  if (error instanceof ApiError) {
    if (error.status === 403) return mutation ? error.message : 'You do not have access to this ticket.';
    if (error.status === 404) return mutation ? error.message : 'This ticket could not be found.';
    if (mutation && [409, 422].includes(error.status)) return error.message;
    if (error.status === 422) return 'Check your ticket information and try again.';
  }
  return 'Unable to load or save ticket information. Please try again.';
}

function TicketActions({ ticket, role, onRefresh, unavailable }) {
  const [status, setStatus] = useState('');
  const [priority, setPriority] = useState('');
  const [assignee, setAssignee] = useState('');
  const [users, setUsers] = useState([]);
  const [usersLoading, setUsersLoading] = useState(true);
  const [usersError, setUsersError] = useState('');
  const [usersRetry, setUsersRetry] = useState(0);
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const transitions = STATUS_TRANSITIONS[ticket.status] || [];
  const canClose = role === 'ADMIN';
  const canEditPriority = canClose && !['RESOLVED', 'CLOSED'].includes(ticket.status);
  const allowedStatuses = transitions.filter((option) => canClose || option !== 'CLOSED');
  const availableAssignees = users.filter((user) => user.id !== ticket.assignee_id);
  const selectedPriority = PRIORITIES.includes(priority) && priority !== ticket.priority ? priority : '';
  const selectedStatus = allowedStatuses.includes(status) ? status : '';
  const selectedAssignee = availableAssignees.some((user) => String(user.id) === assignee) ? assignee : '';

  useEffect(() => {
    let active = true;
    async function loadUsers() {
      setUsersLoading(true);
      setUsersError('');
      try {
        const eligible = [];
        let offset = 0;
        while (active) {
          const page = await usersApi.list({ offset, limit: 100 });
          if (!active) return;
          eligible.push(...page.filter((user) => user.is_active && ['SUPPORT', 'ADMIN'].includes(user.role)));
          if (page.length < 100) break;
          offset += page.length;
        }
        if (active) setUsers(eligible);
      } catch (failure) {
        if (active) setUsersError(ticketError(failure, true));
      } finally {
        if (active) setUsersLoading(false);
      }
    }
    loadUsers();
    return () => { active = false; };
  }, [usersRetry]);

  async function save(action, value) {
    if (pending || unavailable || !value) return;
    setPending(action);
    setError('');
    setNotice('');
    try {
      if (action === 'status') {
        await ticketsApi.updateStatus(ticket.id, value);
        setStatus('');
        setNotice('Ticket status updated.');
      } else if (action === 'priority') {
        await ticketsApi.updatePriority(ticket.id, value);
        setPriority('');
        setNotice('Ticket priority and SLA updated.');
      } else {
        await ticketsApi.assign(ticket.id, Number(value));
        setAssignee('');
        setNotice('Ticket assignment updated.');
      }
      onRefresh();
    } catch (failure) {
      setError(ticketError(failure, true));
      if (failure instanceof ApiError) {
        if ([403, 404, 409, 422].includes(failure.status)) onRefresh();
        if (action === 'assign' && [404, 422].includes(failure.status)) setUsersRetry((value) => value + 1);
      }
    } finally {
      setPending('');
    }
  }

  return (
    <section aria-label="Ticket actions" style={{ borderBottom: '1px solid var(--line)', paddingBottom: 18, marginBottom: 16 }}>
      <h3 className="form-section-title">Ticket actions</h3>
      {transitions.length ? (
        <form className="form-stack" style={{ marginTop: 12, gap: 10 }} onSubmit={(event) => { event.preventDefault(); save('status', selectedStatus); }}>
          <label>Change status
            <select value={selectedStatus} onChange={(event) => setStatus(event.target.value)} disabled={Boolean(pending)}>
              <option value="">Select status</option>
              {transitions.map((option) => (
                <option key={option} value={option} disabled={option === 'CLOSED' && !canClose}>
                  {labelFor(option)}{option === 'CLOSED' && !canClose ? ' (ADMIN only)' : ''}
                </option>
              ))}
            </select>
          </label>
          {!canClose && transitions.includes('CLOSED') && <small className="muted">Only administrators may close tickets.</small>}
          <button type="submit" disabled={Boolean(pending) || unavailable || !selectedStatus}>{pending === 'status' ? 'Updating…' : 'Update status'}</button>
        </form>
      ) : <p className="muted">Closed tickets have no further status transitions.</p>}

      {canEditPriority && <form className="form-stack" style={{ marginTop: 16, gap: 10 }} onSubmit={(event) => { event.preventDefault(); save('priority', selectedPriority); }}>
        <label>Change priority<select value={selectedPriority} disabled={Boolean(pending)} onChange={(event) => setPriority(event.target.value)}>
          <option value="">Select priority</option>
          {PRIORITIES.filter((option) => option !== ticket.priority).map((option) => <option key={option} value={option}>{labelFor(option)}</option>)}
        </select></label>
        <button type="submit" disabled={Boolean(pending) || unavailable || !selectedPriority}>{pending === 'priority' ? 'Updating…' : 'Update priority'}</button>
      </form>}

      <form className="form-stack" style={{ marginTop: 16, gap: 10 }} onSubmit={(event) => { event.preventDefault(); save('assign', selectedAssignee); }}>
        <label>{ticket.assignee_id ? 'Reassign ticket' : 'Assign ticket'}
          <select value={selectedAssignee} onChange={(event) => setAssignee(event.target.value)} disabled={Boolean(pending) || usersLoading || Boolean(usersError)}>
            <option value="">{usersLoading ? 'Loading support staff…' : 'Select an assignee'}</option>
            {availableAssignees.map((user) => <option key={user.id} value={user.id}>{user.full_name} · #{user.id} · {user.role}</option>)}
          </select>
        </label>
        {usersError && <p className="notice error" role="alert">{usersError} <button type="button" className="text-button" onClick={() => setUsersRetry((value) => value + 1)}>Retry</button></p>}
        {!usersLoading && !usersError && !availableAssignees.length && <small className="muted">No other active support or administrator accounts found.</small>}
        <button type="submit" disabled={Boolean(pending) || unavailable || usersLoading || Boolean(usersError) || !selectedAssignee}>
          {pending === 'assign' ? 'Saving…' : ticket.assignee_id ? 'Reassign ticket' : 'Assign ticket'}
        </button>
      </form>
      {error && <p className="notice error" role="alert" style={{ marginTop: 12 }}>{error}</p>}
      {notice && <p className="notice success" role="status" style={{ marginTop: 12 }}>{notice}</p>}
    </section>
  );
}

function SelectField({ label, value, options, placeholder, onChange }) {
  return (
    <label>{label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">{placeholder}</option>
        {options.map((option) => <option key={option} value={option}>{labelFor(option)}</option>)}
      </select>
    </label>
  );
}

function Badge({ value }) {
  return <span className={`ticket-badge ${(value || '').toLowerCase()}`}>{labelFor(value)}</span>;
}

function NewTicketForm({ onCreated, onCancel }) {
  const heading = useRef(null);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState('');
  const [priority, setPriority] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => { heading.current?.focus(); }, []);

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (!title.trim() || !description.trim()) {
      setError('Enter a title and description.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const ticket = await ticketsApi.create({
        title: title.trim(), description: description.trim(),
        category: category || null, priority: priority || null,
      });
      onCreated(ticket.id);
    } catch (failure) {
      setError(failure instanceof ApiError && failure.status === 403
        ? 'Only employees can create support tickets. Your draft has been kept.'
        : ticketError(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel ticket-panel" aria-labelledby="new-ticket-heading">
      <div className="panel-heading"><h2 ref={heading} tabIndex={-1} id="new-ticket-heading">New ticket</h2><button type="button" className="secondary" onClick={onCancel} disabled={busy}>Cancel</button></div>
      <form className="form-stack" onSubmit={submit}>
        <label>Title<input value={title} onChange={(event) => setTitle(event.target.value)} required /></label>
        <label>Description<textarea rows={5} value={description} onChange={(event) => setDescription(event.target.value)} required /></label>
        <SelectField label="Category" value={category} options={CATEGORIES} placeholder="Auto-classify" onChange={setCategory} />
        <SelectField label="Priority" value={priority} options={PRIORITIES} placeholder="Auto-classify" onChange={setPriority} />
        {error && <p className="notice error" role="alert">{error}</p>}
        <button type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create ticket'}</button>
      </form>
    </section>
  );
}

function CommentForm({ ticketId, role, unavailable, onRefresh }) {
  const [body, setBody] = useState('');
  const [internal, setInternal] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const staff = ['ADMIN', 'SUPPORT'].includes(role);

  async function submit(event) {
    event.preventDefault();
    if (saving || unavailable || !body.trim()) return;
    setSaving(true);
    setError('');
    try {
      await ticketsApi.addComment(ticketId, { body: body.trim(), is_internal: staff && internal });
      setBody('');
      setInternal(false);
      onRefresh();
    } catch (failure) {
      setError(ticketError(failure, true));
      if (failure instanceof ApiError && [401, 403, 404].includes(failure.status)) onRefresh();
    } finally {
      setSaving(false);
    }
  }

  return <form className="form-stack" onSubmit={submit}>
    <label>Add comment<textarea rows={3} required value={body} disabled={saving}
      onChange={(event) => setBody(event.target.value)} /></label>
    {staff && <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <input type="checkbox" style={{ width: 'auto' }} checked={internal} disabled={saving}
        onChange={(event) => setInternal(event.target.checked)} /> Internal comment (staff only)
    </label>}
    {error && <p className="notice error" role="alert">{error}</p>}
    <button type="submit" disabled={saving || unavailable || !body.trim()}>
      {saving ? 'Posting...' : 'Post comment'}
    </button>
  </form>;
}

function TicketHistory({ ticketId, detail, role }) {
  const [offset, setOffset] = useState(0);
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setRows([]);
    setError('');
    ticketsApi.history(ticketId, { offset, limit: PAGE_SIZE }, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setRows(result); })
      .catch((failure) => { if (!controller.signal.aborted) setError(ticketError(failure)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [ticketId, offset, detail, role, retry]);

  return <section aria-label="Ticket change history" aria-busy={loading}>
    <h3 className="form-section-title">Change history</h3>
    {loading && <p role="status" className="muted">Loading history...</p>}
    {error && <p className="notice error" role="alert">{error} <button type="button"
      className="text-button" onClick={() => setRetry((value) => value + 1)}>Retry</button></p>}
    {!loading && !error && !rows.length && <p className="muted">No changes on this page.</p>}
    {!loading && !error && rows.length > 0 && <ul className="comment-list">
      {rows.map((row) => <li key={row.id}>
        <strong>{labelFor(row.field_changed)}</strong>
        <p>{row.old_value ?? 'None'} to {row.new_value ?? 'None'}</p>
        <small className="muted">User #{row.actor_id} | {dateFor(row.created_at)}</small>
      </li>)}
    </ul>}
    <div className="pagination">
      <button type="button" className="secondary" disabled={loading || offset === 0}
        onClick={() => setOffset((value) => value - PAGE_SIZE)}>Previous</button>
      <span>Page {offset / PAGE_SIZE + 1}</span>
      <button type="button" className="secondary" disabled={loading || Boolean(error) || rows.length < PAGE_SIZE}
        onClick={() => setOffset((value) => value + PAGE_SIZE)}>Next</button>
    </div>
  </section>;
}

function TicketDetail({ selectedId, detail, loading, error, onClose, onRefresh, role }) {
  const heading = useRef(null);
  const ticket = detail?.ticket?.id === selectedId ? detail.ticket : null;
  const comments = ticket ? detail.comments.filter((comment) => role !== 'EMPLOYEE' || !comment.is_internal) : [];

  useEffect(() => { heading.current?.focus(); }, [selectedId]);

  return (
    <section className="panel ticket-panel" aria-labelledby="detail-heading" aria-busy={loading}>
      <div className="panel-heading">
        <h2 ref={heading} tabIndex={-1} id="detail-heading">Ticket #{selectedId}</h2>
        <button className="secondary" type="button" onClick={onClose}>Close</button>
      </div>
      {loading && <p className="muted" role="status">Refreshing ticket…</p>}
      {error && <div className="notice error" role="alert">{error} {ticket && 'Showing the last loaded details.'} <button type="button" className="text-button" onClick={onRefresh}>Retry</button></div>}
      {ticket && <>
        <h3 className="ticket-title">{ticket.title}</h3>
        <div className="badge-row"><Badge value={ticket.status} /><Badge value={ticket.priority} /></div>
        <div style={{ marginTop: 12 }}><SlaBadge sla={ticket.sla} /></div>
        <p className="ticket-description">{ticket.description}</p>
        <dl className="ticket-metadata">
          <div><dt>Category</dt><dd>{labelFor(ticket.category)}</dd></div>
          <div><dt>Requester</dt><dd>#{ticket.requester_id}</dd></div>
          <div><dt>Assigned to</dt><dd>{ticket.assignee_id ? `#${ticket.assignee_id}` : 'Unassigned'}</dd></div>
          <div><dt>Asset</dt><dd>{ticket.asset_id ? `#${ticket.asset_id}` : 'None'}</dd></div>
          <div><dt>Created</dt><dd>{dateFor(ticket.created_at)}</dd></div>
        </dl>
        {['SUPPORT', 'ADMIN'].includes(role) && (
          <TicketActions key={ticket.id} ticket={ticket} role={role} onRefresh={onRefresh} unavailable={loading || Boolean(error)} />
        )}
        <div className="comments-heading"><h3>Comments</h3><span className="muted">{comments.length}</span></div>
        {comments.length === 0 ? <p className="muted">No comments yet.</p> : (
          <ul className="comment-list">
            {comments.map((comment) => (
              <li key={comment.id}>
                <div className="comment-meta"><strong>User #{comment.author_id}</strong>{comment.is_internal && <span className="ticket-badge at_risk">Internal</span>}</div>
                <p>{comment.body}</p>
                <small className="muted">{dateFor(comment.created_at)}</small>
              </li>
            ))}
          </ul>
        )}
        <CommentForm key={ticket.id + ':' + role} ticketId={ticket.id} role={role}
          unavailable={loading || Boolean(error)} onRefresh={onRefresh} />
        <TicketHistory key={ticket.id + ':' + role} ticketId={ticket.id} detail={detail} role={role} />
      </>}
    </section>
  );
}

export default function TicketQueueView() {
  const { user } = useAuth();
  const canCreate = user.role === 'EMPLOYEE';
  // Subscribe to every authorized ticket, including new tickets that may enter a filter.
  const { connectionState, latestEvent, reconnect } = useTicketSocket();
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [tickets, setTickets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [creating, setCreating] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const [liveNotice, setLiveNotice] = useState('');

  useEffect(() => {
    if (latestEvent?.type === 'tickets.scope_changed' && user.role === 'SUPPORT') {
      setTickets([]);
      setDetail(null);
    }
    const action = EVENT_LABELS[latestEvent?.type];
    if (!action || !Number.isInteger(latestEvent.ticket_id) || (user.role === 'EMPLOYEE' && latestEvent.is_internal)) {
      setLiveNotice('');
      return;
    }
    setLiveNotice(`${action} · Ticket #${latestEvent.ticket_id}`);
    const timer = setTimeout(() => setLiveNotice(''), 5000);
    return () => clearTimeout(timer);
  }, [latestEvent, user.role]);

  useEffect(() => {
    // SLA labels are calculated by the server, even when no ticket event occurs.
    const timer = setInterval(() => setRefresh((value) => value + 1), 60000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    ticketsApi.list({
      status: filters.status || undefined, priority: filters.priority || undefined,
      category: filters.category || undefined, offset, limit: PAGE_SIZE,
    }).then((rows) => {
      if (active) setTickets(rows);
    }).catch((failure) => {
      if (active) { setError(ticketError(failure)); setTickets([]); }
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [filters, offset, refresh, latestEvent, connectionState]);

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null);
      setDetailLoading(false);
      setDetailError('');
      return;
    }
    let active = true;
    setDetailLoading(true);
    setDetailError('');
    Promise.all([ticketsApi.get(selectedId), ticketsApi.comments(selectedId)])
      .then(([ticket, comments]) => {
        if (active) setDetail({ ticket, comments });
      }).catch((failure) => {
        if (active) {
          setDetailError(ticketError(failure));
          if (failure instanceof ApiError && [401, 403, 404].includes(failure.status)) setDetail(null);
        }
      }).finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => { active = false; };
  }, [selectedId, refresh, latestEvent, connectionState]);

  function updateFilter(name, value) {
    setFilters((previous) => ({ ...previous, [name]: value }));
    setOffset(0);
  }

  function openTicket(id) {
    setCreating(false);
    setSelectedId(id);
    setDetailError('');
    if (id === selectedId) reload();
  }

  function reload() {
    setRefresh((value) => value + 1);
  }

  return (
    <AppShell connectionState={connectionState} onReconnect={reconnect} liveNotice={liveNotice}>
      <div className="queue-heading">
        <div>
          <h1>{user.role === 'EMPLOYEE' ? 'My tickets' : user.role === 'SUPPORT' ? 'Assigned tickets' : 'Ticket queue'}</h1>
          <p className="muted">{user.role === 'EMPLOYEE' ? 'Track and submit your support requests.' : user.role === 'SUPPORT' ? 'Manage tickets assigned to you and their service deadlines.' : 'Monitor support requests, assignments and service deadlines.'}</p>
        </div>
        {canCreate && <button type="button" className="new-ticket-button" onClick={() => { setSelectedId(null); setCreating(true); }}>+ New ticket</button>}
      </div>
      <div className={`queue-layout ${(canCreate && creating) || selectedId !== null ? 'with-panel' : ''}`}>
        <section className="panel queue-panel" aria-label="Tickets" aria-busy={loading}>
          <div className="filter-bar">
            <SelectField label="Status" value={filters.status} options={STATUSES} placeholder="All statuses" onChange={(value) => updateFilter('status', value)} />
            <SelectField label="Priority" value={filters.priority} options={PRIORITIES} placeholder="All priorities" onChange={(value) => updateFilter('priority', value)} />
            <SelectField label="Category" value={filters.category} options={CATEGORIES} placeholder="All categories" onChange={(value) => updateFilter('category', value)} />
            <button type="button" className="secondary" onClick={() => { setFilters(EMPTY_FILTERS); setOffset(0); }}>Clear filters</button>
          </div>
          <div className="queue-toolbar">
            <span className="muted" role="status">{loading ? 'Refreshing tickets…' : `${tickets.length} ticket${tickets.length === 1 ? '' : 's'} on this page`}</span>
            <button type="button" className="text-button" onClick={reload}>Refresh</button>
          </div>
          {error ? <p className="notice error" role="alert">{error}</p> : (
            tickets.length ? (
              <div className="table-scroll">
                <table className="ticket-table">
                  <thead><tr><th>Ticket</th><th>Status</th><th>Priority</th><th>Assignee</th><th>SLA</th></tr></thead>
                  <tbody>
                    {tickets.map((ticket) => (
                      <tr key={ticket.id} className={selectedId === ticket.id ? 'selected' : ''}>
                        <td><button type="button" className="ticket-link" onClick={() => openTicket(ticket.id)}>{ticket.title}</button><small className="muted">#{ticket.id} · {labelFor(ticket.category)}</small></td>
                        <td><Badge value={ticket.status} /></td>
                        <td><Badge value={ticket.priority} /></td>
                        <td>{ticket.assignee_id ? `#${ticket.assignee_id}` : 'Unassigned'}</td>
                        <td><SlaBadge sla={ticket.sla} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : !loading && <div className="queue-empty"><h3>No tickets found</h3><p className="muted">{canCreate ? 'Adjust the filters or submit a new support request.' : user.role === 'SUPPORT' ? 'No assigned tickets match these filters.' : 'Adjust the filters to find employee support requests.'}</p></div>
          )}
          <div className="pagination">
            <button type="button" className="secondary" disabled={offset === 0 || loading} onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}>Previous</button>
            <span>Page {offset / PAGE_SIZE + 1}</span>
            <button type="button" className="secondary" disabled={tickets.length < PAGE_SIZE || loading} onClick={() => setOffset((value) => value + PAGE_SIZE)}>Next</button>
          </div>
        </section>
        {canCreate && creating && <NewTicketForm onCancel={() => setCreating(false)} onCreated={(id) => { openTicket(id); reload(); }} />}
        {selectedId !== null && <TicketDetail selectedId={selectedId} detail={detail} loading={detailLoading} error={detailError}
          role={user.role} onClose={() => setSelectedId(null)} onRefresh={reload} />}
      </div>
    </AppShell>
  );
}
