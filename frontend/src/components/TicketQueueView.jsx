import { useEffect, useRef, useState } from 'react';
import { ApiError, ticketsApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useTicketSocket } from '../hooks/useTicketSocket.js';
import AppShell from './AppShell.jsx';

const STATUSES = ['OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'];
const PRIORITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'];
const CATEGORIES = ['HARDWARE', 'SOFTWARE', 'NETWORK', 'ACCESS', 'OTHER'];
const PAGE_SIZE = 20;
const EMPTY_FILTERS = { status: '', priority: '', category: '' };

const labelFor = (value) => value ? value.replaceAll('_', ' ').toLowerCase().replace(/^./, (letter) => letter.toUpperCase()) : '—';
const dateFor = (value) => value ? new Date(value).toLocaleString() : '—';

function ticketError(error) {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'You do not have access to this ticket.';
    if (error.status === 404) return 'This ticket could not be found.';
    if (error.status === 422) return 'Check your ticket information and try again.';
  }
  return 'Unable to load or save ticket information. Please try again.';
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
      setError(ticketError(failure));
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

function TicketDetail({ selectedId, detail, loading, error, onClose, onRefresh, isEmployee }) {
  const heading = useRef(null);
  const ticket = detail?.ticket?.id === selectedId ? detail.ticket : null;
  const comments = ticket ? detail.comments.filter((comment) => !isEmployee || !comment.is_internal) : [];

  useEffect(() => { heading.current?.focus(); }, [selectedId]);

  return (
    <section className="panel ticket-panel" aria-labelledby="detail-heading" aria-busy={loading}>
      <div className="panel-heading">
        <h2 ref={heading} tabIndex={-1} id="detail-heading">Ticket #{selectedId}</h2>
        <button className="secondary" type="button" onClick={onClose}>Close</button>
      </div>
      {loading && <p className="muted" role="status">Refreshing ticket…</p>}
      {error && <div className="notice error" role="alert">{error} <button type="button" className="text-button" onClick={onRefresh}>Retry</button></div>}
      {ticket && !error && <>
        <h3 className="ticket-title">{ticket.title}</h3>
        <div className="badge-row"><Badge value={ticket.status} /><Badge value={ticket.priority} /><Badge value={ticket.sla?.sla_status} /></div>
        <p className="ticket-description">{ticket.description}</p>
        <dl className="ticket-metadata">
          <div><dt>Category</dt><dd>{labelFor(ticket.category)}</dd></div>
          <div><dt>Requester</dt><dd>#{ticket.requester_id}</dd></div>
          <div><dt>Assigned to</dt><dd>{ticket.assignee_id ? `#${ticket.assignee_id}` : 'Unassigned'}</dd></div>
          <div><dt>Asset</dt><dd>{ticket.asset_id ? `#${ticket.asset_id}` : 'None'}</dd></div>
          <div><dt>Created</dt><dd>{dateFor(ticket.created_at)}</dd></div>
          <div><dt>SLA deadline</dt><dd>{dateFor(ticket.sla?.due_at)}</dd></div>
        </dl>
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
      </>}
    </section>
  );
}

export default function TicketQueueView() {
  const { user } = useAuth();
  // Subscribe to every authorized ticket, including new tickets that may enter a filter.
  const { connectionState, latestEvent } = useTicketSocket();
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
    if (selectedId === null) return;
    let active = true;
    setDetailLoading(true);
    setDetailError('');
    Promise.all([ticketsApi.get(selectedId), ticketsApi.comments(selectedId)])
      .then(([ticket, comments]) => {
        if (active) setDetail({ ticket, comments });
      }).catch((failure) => {
        if (active) { setDetailError(ticketError(failure)); setDetail(null); }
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
  }

  function reload() {
    setRefresh((value) => value + 1);
  }

  return (
    <AppShell connectionState={connectionState}>
      <div className="queue-heading">
        <div>
          <h1>{user.role === 'EMPLOYEE' ? 'My tickets' : 'Ticket queue'}</h1>
          <p className="muted">{user.role === 'EMPLOYEE' ? 'Track and submit your support requests.' : 'Monitor support requests, assignments and service deadlines.'}</p>
        </div>
        <button type="button" className="new-ticket-button" onClick={() => { setSelectedId(null); setCreating(true); }}>+ New ticket</button>
      </div>
      <div className={`queue-layout ${creating || selectedId !== null ? 'with-panel' : ''}`}>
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
                        <td><Badge value={ticket.sla?.sla_status} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : !loading && <div className="queue-empty"><h3>No tickets found</h3><p className="muted">Adjust the filters or submit a new support request.</p></div>
          )}
          <div className="pagination">
            <button type="button" className="secondary" disabled={offset === 0 || loading} onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}>Previous</button>
            <span>Page {offset / PAGE_SIZE + 1}</span>
            <button type="button" className="secondary" disabled={tickets.length < PAGE_SIZE || loading} onClick={() => setOffset((value) => value + PAGE_SIZE)}>Next</button>
          </div>
        </section>
        {creating && <NewTicketForm onCancel={() => setCreating(false)} onCreated={(id) => { openTicket(id); reload(); }} />}
        {selectedId !== null && <TicketDetail selectedId={selectedId} detail={detail} loading={detailLoading} error={detailError}
          isEmployee={user.role === 'EMPLOYEE'} onClose={() => setSelectedId(null)} onRefresh={reload} />}
      </div>
    </AppShell>
  );
}
