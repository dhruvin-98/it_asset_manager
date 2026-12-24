import { Fragment, useEffect, useRef, useState } from 'react';
import { activityLogsApi, adminUsersApi, ApiError, getToken, invalidateToken, usersApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';

/** @typedef {{id: number, full_name: string, email: string, role: string, is_active: boolean}} User */
/** @typedef {{items: User[], total: number, offset: number, limit: number}} UserPage */
/** @typedef {{role: string, status: string, search: string}} Filters */
/** @typedef {{user: User, kind: 'role', role: string} | {user: User, kind: 'status', isActive: boolean}} Change */

const ROLES = ['ADMIN', 'SUPPORT', 'EMPLOYEE'];
const PAGE_SIZE = 20;
const SEARCH_BATCH_SIZE = 100;
const EMPTY_FILTERS = { role: '', status: '', search: '' };
const EMPTY_USER = { full_name: '', email: '', password: '', role: 'EMPLOYEE' };

function userError(error, fallback) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Your session has expired. Please sign in again.';
    if (error.status === 403) return `Access denied (403). ${error.message}`;
    if ([404, 409, 422].includes(error.status)) return `${error.message} (${error.status})`;
  }
  return fallback;
}

/** @param {User} user @param {string} search */
function matchesSearch(user, search) {
  return user.full_name.toLowerCase().includes(search) || user.email.toLowerCase().includes(search)
    || String(user.id) === search;
}

/**
 * @param {Filters} filters
 * @param {number} offset
 * @param {{signal: AbortSignal, accessToken: string}} options
 * @returns {Promise<UserPage>}
 */
async function loadUsers(filters, offset, options) {
  const query = {
    role: filters.role || undefined,
    is_active: filters.status === '' ? undefined : filters.status === 'true',
  };
  const search = filters.search.trim().toLowerCase();
  if (!search) return adminUsersApi.list({ ...query, offset, limit: PAGE_SIZE }, options);

  // Search every server-filtered page so matches outside the visible page are included.
  const items = [];
  let total = 0;
  let cursor = 0;
  while (!options.signal.aborted) {
    const page = await adminUsersApi.list({ ...query, offset: cursor, limit: SEARCH_BATCH_SIZE }, options);
    for (const user of page.items) {
      if (!matchesSearch(user, search)) continue;
      if (total >= offset && total < offset + PAGE_SIZE) items.push(user);
      total += 1;
    }
    cursor += page.items.length;
    if (page.items.length === 0 || cursor >= page.total) break;
  }
  return { items, total, offset, limit: PAGE_SIZE };
}

/** @param {{change: Change, actorId: number, busy: boolean, onConfirm: () => void, onCancel: () => void}} props */
function ChangeConfirmation({ change, actorId, busy, onConfirm, onCancel }) {
  const isRole = change.kind === 'role';
  const action = isRole ? 'Change role' : change.isActive ? 'Activate account' : 'Deactivate account';
  return (
    <div className="admin-confirmation">
      <div>
        <strong>{action} for {change.user.full_name}?</strong>
        <p>{isRole
          ? `Change access from ${change.user.role} to ${change.role}.`
          : change.isActive ? 'This account will be able to sign in.' : 'This account will lose access to the system.'}</p>
        {isRole && change.user.id === actorId && <p>Changing your own role will sign you out if successful.</p>}
      </div>
      <div className="action-row">
        <button type="button" className={!isRole && !change.isActive ? 'admin-danger-button' : ''}
          disabled={busy} onClick={onConfirm}>{busy ? 'Saving…' : `Confirm ${action.toLowerCase()}`}</button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

/** @param {{actor: User, token: string}} props */
function AdminConsole({ actor, token }) {
  const [draft, setDraft] = useState(EMPTY_FILTERS);
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [page, setPage] = useState(/** @type {UserPage | null} */ (null));
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const [denied, setDenied] = useState(false);
  const [pending, setPending] = useState(/** @type {Change | null} */ (null));
  const [saving, setSaving] = useState(false);
  const [newUser, setNewUser] = useState(EMPTY_USER);
  const [createError, setCreateError] = useState('');
  const [createNotice, setCreateNotice] = useState('');
  const [creating, setCreating] = useState(false);
  const mutation = useRef(/** @type {AbortController | null} */ (null));

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setListError('');
    loadUsers(filters, offset, { signal: controller.signal, accessToken: token })
      .then((result) => {
        if (controller.signal.aborted || getToken() !== token) return;
        if (offset > 0 && offset >= result.total) {
          setOffset(Math.max(0, Math.floor((result.total - 1) / PAGE_SIZE) * PAGE_SIZE));
          return;
        }
        setPage(result);
        setDenied(false);
      })
      .catch((error) => {
        if (controller.signal.aborted || getToken() !== token) return;
        setListError(userError(error, 'Unable to load users. Please try again.'));
      })
      .finally(() => {
        if (!controller.signal.aborted && getToken() === token) setLoading(false);
      });
    return () => controller.abort();
  }, [filters, offset, refresh, token]);

  useEffect(() => {
    setPage(null);
    setPending(null);
    setSaving(false);
    setActionError('');
    setNotice('');
    setDenied(false);
    setNewUser(EMPTY_USER);
    setCreateError('');
    setCreateNotice('');
    setCreating(false);
    return () => {
      mutation.current?.abort();
      mutation.current = null;
    };
  }, [token]);

  function applyFilters(next) {
    setFilters({ ...next, search: next.search.trim() });
    setOffset(0);
    setActionError('');
    setNotice('');
  }

  /** @param {Change} change */
  function proposeChange(change) {
    setActionError('');
    setNotice('');
    setPending(change);
  }

  async function confirmChange() {
    if (!pending || mutation.current) return;
    const change = pending;
    const controller = new AbortController();
    mutation.current = controller;
    setSaving(true);
    setActionError('');
    setNotice('');
    try {
      const options = { signal: controller.signal, accessToken: token };
      const updated = change.kind === 'role'
        ? await adminUsersApi.updateRole(change.user.id, change.role, options)
        : await adminUsersApi.updateStatus(change.user.id, change.isActive, options);
      if (controller.signal.aborted || getToken() !== token) return;
      if (updated.id === actor.id && (updated.role !== 'ADMIN' || !updated.is_active)) {
        invalidateToken(token);
        return;
      }
      // Keep the committed value visible even if the subsequent refresh fails.
      setPage((previous) => previous && ({
        ...previous, items: previous.items.map((user) => user.id === updated.id ? updated : user),
      }));
      setNotice(`${updated.full_name}: ${change.kind === 'role' ? `role updated to ${updated.role}` : updated.is_active ? 'account activated' : 'account deactivated'}.`);
      setRefresh((value) => value + 1);
    } catch (error) {
      if (controller.signal.aborted || getToken() !== token) return;
      setActionError(userError(error, 'Unable to update the account. Please try again.'));
      if (error instanceof ApiError && error.status === 403) setDenied(true);
    } finally {
      if (mutation.current === controller) {
        mutation.current = null;
        if (!controller.signal.aborted && getToken() === token) {
          setSaving(false);
          setPending(null);
        }
      }
    }
  }

  async function createUser(event) {
    event.preventDefault();
    if (mutation.current || pending || denied) return;
    setCreateNotice('');
    setCreateError('');
    if (!newUser.full_name.trim() || newUser.password.length < 8) {
      setCreateError('Enter a full name and a password of at least 8 characters.');
      return;
    }
    const controller = new AbortController();
    mutation.current = controller;
    setCreating(true);
    try {
      const created = await usersApi.create({ ...newUser, full_name: newUser.full_name.trim(), email: newUser.email.trim() },
        { signal: controller.signal, accessToken: token });
      if (controller.signal.aborted || getToken() !== token) return;
      setNewUser(EMPTY_USER);
      setCreateNotice(`${created.full_name} created as ${created.role}.`);
      setRefresh((value) => value + 1);
    } catch (error) {
      if (controller.signal.aborted || getToken() !== token) return;
      setCreateError(error instanceof ApiError && error.status === 422
        ? 'Check the name, email, password and role.'
        : userError(error, 'Unable to create the account. Please try again.'));
      if (error instanceof ApiError && error.status === 403) setDenied(true);
    } finally {
      if (mutation.current === controller) {
        mutation.current = null;
        if (!controller.signal.aborted && getToken() === token) setCreating(false);
      }
    }
  }

  const controlsLocked = saving || creating || Boolean(pending);
  const actionsDisabled = loading || controlsLocked || Boolean(listError) || denied;
  const numberShown = page?.items.length ?? 0;

  return (
    <>
      <div className="queue-heading">
        <div><h1>User management</h1><p className="muted">Manage account roles and access to the workspace.</p></div>
        <button type="button" className="secondary" disabled={loading || controlsLocked}
          onClick={() => { setActionError(''); setNotice(''); setRefresh((value) => value + 1); }}>Refresh</button>
      </div>
      <section className="panel ticket-panel" aria-labelledby="create-user-heading" aria-busy={creating}>
        <h2 id="create-user-heading">Create user</h2>
        <form className="form-stack" onSubmit={createUser}>
          <label>Full name<input value={newUser.full_name} disabled={controlsLocked || denied} required
            onChange={(event) => setNewUser({ ...newUser, full_name: event.target.value })} /></label>
          <label>Email<input type="email" value={newUser.email} disabled={controlsLocked || denied} required
            onChange={(event) => setNewUser({ ...newUser, email: event.target.value })} /></label>
          <label>Initial password<input type="password" autoComplete="new-password" minLength={8} value={newUser.password} disabled={controlsLocked || denied} required
            onChange={(event) => setNewUser({ ...newUser, password: event.target.value })} /></label>
          <label>Role<select value={newUser.role} disabled={controlsLocked || denied}
            onChange={(event) => setNewUser({ ...newUser, role: event.target.value })}>
            {ROLES.map((role) => <option key={role}>{role}</option>)}
          </select></label>
          {createError && <p className="notice error" role="alert">{createError}</p>}
          {createNotice && <p className="notice success" role="status">{createNotice}</p>}
          <button type="submit" disabled={controlsLocked || denied}>{creating ? 'Creating…' : 'Create user'}</button>
        </form>
      </section>
      <section className="panel queue-panel" aria-label="User management" aria-busy={loading || saving}>
        <form className="filter-bar admin-filters" onSubmit={(event) => { event.preventDefault(); applyFilters(draft); }}>
          <label>Search<input type="search" placeholder="Name, email or ID" value={draft.search} disabled={controlsLocked}
            onChange={(event) => setDraft({ ...draft, search: event.target.value })} /></label>
          <label>Role<select value={draft.role} disabled={controlsLocked} onChange={(event) => setDraft({ ...draft, role: event.target.value })}>
            <option value="">All roles</option>{ROLES.map((role) => <option key={role}>{role}</option>)}
          </select></label>
          <label>Status<select value={draft.status} disabled={controlsLocked} onChange={(event) => setDraft({ ...draft, status: event.target.value })}>
            <option value="">All statuses</option><option value="true">Active</option><option value="false">Inactive</option>
          </select></label>
          <div className="action-row">
            <button type="submit" disabled={controlsLocked}>Apply filters</button>
            <button type="button" className="secondary" disabled={controlsLocked}
              onClick={() => { setDraft(EMPTY_FILTERS); applyFilters(EMPTY_FILTERS); }}>Clear</button>
          </div>
        </form>
        <div className="queue-toolbar">
          <span className="muted" role="status">{loading ? 'Loading users…' : listError && page ? 'Showing last loaded results' : page ? `${page.total} ${page.total === 1 ? 'user' : 'users'}` : 'Users unavailable'}</span>
        </div>
        {listError && <p className="notice error" role="alert">{listError}</p>}
        {actionError && <p className="notice error" role="alert">{actionError}</p>}
        {notice && <p className="notice success" role="status">{notice}</p>}
        {numberShown > 0 && (
          <div className="table-scroll">
            <table className="ticket-table admin-table">
              <thead><tr><th>Account</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>{page.items.map((user) => (
                <Fragment key={user.id}>
                  <tr>
                    <td><strong>{user.full_name}</strong>{user.id === actor.id && <span className="admin-you">You</span>}
                      <small className="muted">{user.email} · #{user.id}</small></td>
                    <td>
                      <select aria-label={`Role for ${user.full_name}`} value={user.role} disabled={actionsDisabled || !user.is_active}
                        onChange={(event) => proposeChange({ user, kind: 'role', role: event.target.value })}>
                        {ROLES.map((role) => <option key={role}>{role}</option>)}
                      </select>
                      {!user.is_active && <small className="muted">Activate to edit role</small>}
                    </td>
                    <td><span className={`ticket-badge ${user.is_active ? 'asset-available' : 'asset-retired'}`}>{user.is_active ? 'Active' : 'Inactive'}</span></td>
                    <td><button type="button" className={`secondary ${user.is_active ? 'admin-danger' : ''}`} disabled={actionsDisabled}
                      aria-label={`${user.is_active ? 'Deactivate' : 'Activate'} ${user.full_name}`}
                      onClick={() => proposeChange({ user, kind: 'status', isActive: !user.is_active })}>
                      {user.is_active ? 'Deactivate' : 'Activate'}</button></td>
                  </tr>
                  {pending?.user.id === user.id && (
                    <tr className="admin-confirmation-row"><td colSpan={4}>
                      <ChangeConfirmation change={pending} actorId={actor.id} busy={saving} onConfirm={confirmChange} onCancel={() => setPending(null)} />
                    </td></tr>
                  )}
                </Fragment>
              ))}</tbody>
            </table>
          </div>
        )}
        {!loading && !listError && page && numberShown === 0 && <div className="queue-empty"><h3>No users found</h3><p className="muted">Try clearing or changing the filters.</p></div>}
        {page && (
          <div className="pagination">
            <button type="button" className="secondary" disabled={actionsDisabled || page.offset === 0}
              onClick={() => setOffset(Math.max(0, page.offset - PAGE_SIZE))}>Previous</button>
            <span>{numberShown ? `${page.offset + 1}–${page.offset + numberShown} of ${page.total}` : `0 of ${page.total}`}</span>
            <button type="button" className="secondary" disabled={actionsDisabled || page.offset + PAGE_SIZE >= page.total}
              onClick={() => setOffset(page.offset + PAGE_SIZE)}>Next</button>
          </div>
        )}
      </section>
    </>
  );
}

/** @typedef {{id: number, actor_id: number | null, action: string, entity_type: string,
 * entity_id: number | null, outcome: string, details: object, created_at: string}} ActivityLog */
/** @typedef {{items: ActivityLog[], total: number, offset: number, limit: number}} ActivityPage */

function ActivityLogs({ token }) {
  const [draft, setDraft] = useState({ action: '', entity_type: '', outcome: '' });
  const [filters, setFilters] = useState(draft);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState(/** @type {ActivityPage | null} */ (null));
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setPage(null);
    activityLogsApi.list({
      action: filters.action.trim() || undefined,
      entity_type: filters.entity_type.trim() || undefined,
      outcome: filters.outcome || undefined,
      offset, limit: PAGE_SIZE,
    }, { signal: controller.signal, accessToken: token })
      .then((result) => {
        if (!controller.signal.aborted && getToken() === token) setPage(result);
      })
      .catch((failure) => {
        if (!controller.signal.aborted && getToken() === token) {
          setError(userError(failure, 'Unable to load activity logs. Please try again.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted && getToken() === token) setLoading(false);
      });
    return () => controller.abort();
  }, [filters, offset, refresh, token]);

  return <section className="panel queue-panel" aria-label="Activity logs" aria-busy={loading}>
    <div className="queue-heading">
      <div><h1>Activity Logs</h1><p className="muted">Read-only audit events, newest first.</p></div>
      <button type="button" className="secondary" disabled={loading}
        onClick={() => setRefresh((value) => value + 1)}>Refresh</button>
    </div>
    <form className="filter-bar admin-filters" onSubmit={(event) => {
      event.preventDefault(); setOffset(0); setFilters({ ...draft });
    }}>
      <label>Action<input value={draft.action} maxLength={80} placeholder="Exact action"
        onChange={(event) => setDraft({ ...draft, action: event.target.value })} /></label>
      <label>Entity type<input value={draft.entity_type} maxLength={40} placeholder="e.g. ticket"
        onChange={(event) => setDraft({ ...draft, entity_type: event.target.value })} /></label>
      <label>Outcome<select value={draft.outcome} onChange={(event) => setDraft({ ...draft, outcome: event.target.value })}>
        <option value="">All outcomes</option><option>SUCCESS</option><option>FAILURE</option>
      </select></label>
      <div className="action-row">
        <button type="submit">Apply filters</button>
        <button type="button" className="secondary" onClick={() => {
          const empty = { action: '', entity_type: '', outcome: '' };
          setDraft(empty); setFilters(empty); setOffset(0);
        }}>Clear</button>
      </div>
    </form>
    {loading && <p className="muted" role="status">Loading activity logs...</p>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {!loading && !error && page && page.items.length === 0 && <div className="queue-empty">
      <h3>No activity logs found</h3><p className="muted">Try clearing or changing the filters.</p>
    </div>}
    {!loading && !error && page && page.items.length > 0 && <div className="table-scroll">
      <table className="ticket-table">
        <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Entity</th><th>Outcome</th><th>Details</th></tr></thead>
        <tbody>{page.items.map((row) => <tr key={row.id}>
          <td>{new Date(row.created_at).toLocaleString()}</td>
          <td>{row.actor_id === null ? 'Unknown' : `#${row.actor_id}`}</td>
          <td>{row.action}</td>
          <td>{row.entity_type}{row.entity_id != null && ` #${row.entity_id}`}</td>
          <td>{row.outcome}</td>
          <td style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{JSON.stringify(row.details)}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    <div className="pagination">
      <button type="button" className="secondary" disabled={loading || offset === 0}
        onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}>Previous</button>
      <span>{page ? `Page ${offset / PAGE_SIZE + 1} | ${page.total} events` : `Page ${offset / PAGE_SIZE + 1}`}</span>
      <button type="button" className="secondary" disabled={loading || !page || offset + PAGE_SIZE >= page.total}
        onClick={() => setOffset((value) => value + PAGE_SIZE)}>Next</button>
    </div>
  </section>;
}

export default function AdminView() {
  const { user, token } = useAuth();
  const [tab, setTab] = useState('users');
  if (user?.role !== 'ADMIN') {
    return <section className="panel empty-panel"><h1>Admin access restricted</h1><p className="muted">User management is available to administrators only.</p></section>;
  }
  return <>
    <nav className="action-row" aria-label="Administration sections" style={{ marginBottom: 16 }}>
      <button type="button" className={tab === 'users' ? '' : 'secondary'} aria-pressed={tab === 'users'}
        onClick={() => setTab('users')}>User management</button>
      <button type="button" className={tab === 'logs' ? '' : 'secondary'} aria-pressed={tab === 'logs'}
        onClick={() => setTab('logs')}>Activity Logs</button>
    </nav>
    {tab === 'users' ? <AdminConsole actor={user} token={token} /> : <ActivityLogs key={token} token={token} />}
  </>;
}
