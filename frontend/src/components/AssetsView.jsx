import { useEffect, useRef, useState } from 'react';
import { ApiError, assetsApi, usersApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';

const SPEC_FIELDS = {
  LAPTOP: [['cpu', 'CPU', 'text'], ['ram_gb', 'RAM (GB)', 'integer'], ['storage_gb', 'Storage (GB)', 'integer']],
  MONITOR: [['screen_size_inches', 'Screen size (inches)', 'number'], ['resolution', 'Resolution', 'text']],
  KEYBOARD: [['layout', 'Layout', 'text'], ['connection_type', 'Connection type', 'text']],
  MOUSE: [['dpi', 'DPI', 'integer'], ['connection_type', 'Connection type', 'text']],
  PRINTER: [['print_type', 'Print type', 'text'], ['color', 'Color printing', 'boolean']],
};
const CATEGORIES = Object.keys(SPEC_FIELDS);
const RETURN_STATUSES = ['AVAILABLE', 'MAINTENANCE', 'RETIRED', 'LOST'];
const STATUSES = ['AVAILABLE', 'ASSIGNED', 'MAINTENANCE', 'RETIRED', 'LOST'];
const PAGE_SIZE = 20;
const labelFor = (value) => value.replaceAll('_', ' ').toLowerCase().replace(/^./, (letter) => letter.toUpperCase());
const dateFor = (value) => value ? new Date(value).toLocaleString() : '—';

function assetError(error) {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'You do not have permission to perform this action.';
    if (error.status === 404) return 'The asset or user could not be found.';
    if ([409, 422].includes(error.status)) return error.message;
  }
  return 'Unable to load or save asset information. Please try again.';
}

function SelectField({ label, value, options, placeholder = '', onChange, disabled = false }) {
  return (
    <label>{label}
      <select value={value} onChange={(event) => onChange(event.target.value)} disabled={disabled} required={!placeholder}>
        {placeholder && <option value="">{placeholder}</option>}
        {options.map((option) => <option key={option} value={option}>{labelFor(option)}</option>)}
      </select>
    </label>
  );
}

function StatusBadge({ status }) {
  return <span className={`ticket-badge asset-${status.toLowerCase()}`}>{labelFor(status)}</span>;
}

function SpecificationInput({ field, label, type, value, onChange, disabled }) {
  if (type === 'boolean') {
    return (
      <label>{label}
        <select required value={value} disabled={disabled} onChange={(event) => onChange(field, event.target.value)}>
          <option value="">Select an option</option>
          <option value="true">Yes</option>
          <option value="false">No</option>
        </select>
      </label>
    );
  }
  return (
    <label>{label}
      <input required type={type === 'text' ? 'text' : 'number'} value={value} disabled={disabled}
        min={type === 'integer' ? 1 : type === 'number' ? 0 : undefined}
        step={type === 'number' ? 'any' : type === 'integer' ? 1 : undefined}
        onChange={(event) => onChange(field, event.target.value)} />
    </label>
  );
}

function AssetEditor({ asset, busy, onSubmit, onCancel }) {
  const [name, setName] = useState(asset?.name || '');
  const [tag, setTag] = useState(asset?.asset_tag || '');
  const [serial, setSerial] = useState(asset?.serial_number || '');
  const [category, setCategory] = useState(asset?.category || 'LAPTOP');
  const [status, setStatus] = useState(asset?.status || 'AVAILABLE');
  const [values, setValues] = useState(() => Object.fromEntries(
    Object.entries(asset?.specs || {}).map(([key, value]) => [key, String(value)]),
  ));
  const [error, setError] = useState('');

  function submit(event) {
    event.preventDefault();
    if (busy) return;
    setError('');
    if (!name.trim() || (!asset && (!tag.trim() || !serial.trim()))) {
      setError('Enter the required asset identity and name.');
      return;
    }
    // Keep existing additional JSON specification fields when editing.
    const specs = { ...asset?.specs };
    for (const [field, label, type] of SPEC_FIELDS[category]) {
      const value = values[field]?.trim() || '';
      if (!value) { setError(`${label} is required.`); return; }
      if (type === 'integer' || type === 'number') {
        const number = Number(value);
        if (!Number.isFinite(number) || number <= 0 || (type === 'integer' && !Number.isSafeInteger(number))) {
          setError(`${label} must be a positive ${type}.`);
          return;
        }
        specs[field] = number;
      } else {
        specs[field] = type === 'boolean' ? value === 'true' : value;
      }
    }
    if (!asset) {
      onSubmit({ name: name.trim(), asset_tag: tag.trim(), serial_number: serial.trim(), category, specs });
      return;
    }
    const body = {};
    if (name.trim() !== asset.name) body.name = name.trim();
    if (JSON.stringify(specs) !== JSON.stringify(asset.specs)) body.specs = specs;
    if (!asset.active_assignment && status !== asset.status) body.status = status;
    if (Object.keys(body).length === 0) { onCancel(); return; }
    onSubmit(body);
  }

  return (
    <form className="form-stack asset-form" onSubmit={submit}>
      <label>Asset name<input required value={name} onChange={(event) => setName(event.target.value)} disabled={busy} /></label>
      {!asset && <>
        <label>Asset tag<input required value={tag} onChange={(event) => setTag(event.target.value)} disabled={busy} /></label>
        <label>Serial number<input required value={serial} onChange={(event) => setSerial(event.target.value)} disabled={busy} /></label>
        <SelectField label="Category" value={category} options={CATEGORIES} disabled={busy}
          onChange={(value) => { setCategory(value); setValues({}); }} />
      </>}
      {asset && !asset.active_assignment && <SelectField label="Status" value={status} options={RETURN_STATUSES} onChange={setStatus} disabled={busy} />}
      {asset?.active_assignment && <p className="muted">Use the lifecycle actions to change the assignment status.</p>}
      <h3 className="form-section-title">Specifications</h3>
      {SPEC_FIELDS[category].map(([field, label, type]) => (
        <SpecificationInput key={field} field={field} label={label} type={type} value={values[field] ?? ''} disabled={busy}
          onChange={(key, value) => setValues((previous) => ({ ...previous, [key]: value }))} />
      ))}
      {error && <p className="notice error" role="alert">{error}</p>}
      <div className="action-row">
        <button type="submit" disabled={busy}>{busy ? 'Saving…' : asset ? 'Save changes' : 'Create asset'}</button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function LifecycleForm({ asset, mode, busy, onSubmit, onCancel }) {
  const [users, setUsers] = useState([]);
  const [usersLoading, setUsersLoading] = useState(mode !== 'return');
  const [usersError, setUsersError] = useState('');
  const [retry, setRetry] = useState(0);
  const [assignee, setAssignee] = useState('');
  const [status, setStatus] = useState('AVAILABLE');
  const [notes, setNotes] = useState('');

  useEffect(() => {
    if (mode === 'return') return;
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
          eligible.push(...page.filter((user) => user.is_active && user.id !== asset.active_assignment?.user_id));
          if (page.length < 100) break;
          offset += page.length;
        }
        if (active) setUsers(eligible);
      } catch (error) {
        if (active) setUsersError(assetError(error));
      } finally {
        if (active) setUsersLoading(false);
      }
    }
    loadUsers();
    return () => { active = false; };
  }, [asset.active_assignment?.user_id, mode, retry]);

  function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (mode === 'return') {
      onSubmit({ status, notes: notes.trim() || null });
    } else if (!usersLoading && !usersError && users.some((user) => String(user.id) === assignee)) {
      onSubmit({ user_id: Number(assignee), notes: notes.trim() || null });
    }
  }

  return (
    <form className="form-stack asset-form" onSubmit={submit}>
      <h3 className="form-section-title">{labelFor(mode)} asset</h3>
      {mode === 'return' ? (
        <SelectField label="Status after return" value={status} options={RETURN_STATUSES} onChange={setStatus} disabled={busy} />
      ) : (
        <>
          <label>Assignee
            <select required value={assignee} disabled={busy || usersLoading || Boolean(usersError)} onChange={(event) => setAssignee(event.target.value)}>
              <option value="">{usersLoading ? 'Loading active users…' : 'Select an active user'}</option>
              {users.map((user) => <option key={user.id} value={user.id}>{user.full_name} · #{user.id} · {user.role}</option>)}
            </select>
          </label>
          {usersError && <p className="notice error" role="alert">{usersError} <button type="button" className="text-button" onClick={() => setRetry((value) => value + 1)}>Retry</button></p>}
          {!usersLoading && !usersError && users.length === 0 && <p className="muted">No eligible active users found.</p>}
        </>
      )}
      <label>Notes (optional)<textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} disabled={busy} /></label>
      <div className="action-row">
        <button type="submit" disabled={busy || (mode !== 'return' && (usersLoading || Boolean(usersError) || !assignee))}>
          {busy ? 'Saving…' : `${labelFor(mode)} asset`}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function Assignment({ assignment }) {
  return (
    <li>
      <div className="comment-meta"><strong>User #{assignment.user_id}</strong><span className="ticket-badge">{assignment.returned_at ? 'Returned' : 'Active'}</span></div>
      <dl className="assignment-dates">
        <div><dt>Assigned by</dt><dd>User #{assignment.assigned_by_id}</dd></div>
        <div><dt>Assigned</dt><dd>{dateFor(assignment.assigned_at)}</dd></div>
        <div><dt>Returned</dt><dd>{dateFor(assignment.returned_at)}</dd></div>
      </dl>
      {assignment.notes && <p>{assignment.notes}</p>}
    </li>
  );
}

function AssetDetails({ detail, canEdit, canManage, mode, busy, onMode, onSubmit }) {
  const { asset, history } = detail;
  const active = asset.active_assignment;
  return (
    <>
      <h3 className="ticket-title">{asset.name}</h3>
      <div className="badge-row"><StatusBadge status={asset.status} /><span className="ticket-badge">{labelFor(asset.category)}</span></div>
      <dl className="ticket-metadata">
        <div><dt>Asset tag</dt><dd>{asset.asset_tag}</dd></div>
        <div><dt>Serial number</dt><dd>{asset.serial_number}</dd></div>
        <div><dt>Created</dt><dd>{dateFor(asset.created_at)}</dd></div>
        <div><dt>Last updated</dt><dd>{dateFor(asset.updated_at)}</dd></div>
      </dl>
      <h3 className="form-section-title">Specifications</h3>
      <dl className="asset-specs">
        {Object.entries(asset.specs).map(([key, value]) => (
          <div key={key}><dt>{SPEC_FIELDS[asset.category].find(([field]) => field === key)?.[1] || labelFor(key)}</dt>
            <dd>{typeof value === 'boolean' ? value ? 'Yes' : 'No' : typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd></div>
        ))}
      </dl>
      <h3 className="form-section-title">Current assignment</h3>
      {active ? <ul className="comment-list"><Assignment assignment={active} /></ul> : <p className="muted">Unassigned</p>}
      {!mode && (canEdit || canManage) && (
        <div className="action-row asset-actions">
          {canEdit && <button type="button" className="secondary" disabled={busy} onClick={() => onMode('edit')}>Edit asset</button>}
          {canManage && !active && !['RETIRED', 'LOST'].includes(asset.status) && <button type="button" disabled={busy} onClick={() => onMode('assign')}>Assign</button>}
          {canManage && active && !['RETIRED', 'LOST'].includes(asset.status) && <button type="button" disabled={busy} onClick={() => onMode('reassign')}>Reassign</button>}
          {canManage && active && <button type="button" className="secondary" disabled={busy} onClick={() => onMode('return')}>Return</button>}
        </div>
      )}
      {mode === 'edit' && canEdit && <AssetEditor key={`edit-${asset.id}`} asset={asset} busy={busy} onSubmit={onSubmit} onCancel={() => onMode(null)} />}
      {canManage && ['assign', 'reassign', 'return'].includes(mode) && (
        <LifecycleForm key={`${mode}-${asset.id}`} asset={asset} mode={mode} busy={busy} onSubmit={onSubmit} onCancel={() => onMode(null)} />
      )}
      <div className="comments-heading"><h3>Assignment history</h3><span className="muted">{history.length}</span></div>
      {history.length ? <ul className="comment-list">{history.map((assignment) => <Assignment key={assignment.id} assignment={assignment} />)}</ul>
        : <p className="muted">No assignment history yet.</p>}
    </>
  );
}

export default function AssetsView() {
  const { user } = useAuth();
  const canEdit = user.role === 'ADMIN';
  const canManage = canEdit || user.role === 'SUPPORT';
  const [category, setCategory] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [assets, setAssets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState('');
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const [mode, setMode] = useState(null);
  const [busy, setBusy] = useState(false);
  const [mutationError, setMutationError] = useState('');
  const [notice, setNotice] = useState('');
  const heading = useRef(null);
  const creating = mode === 'create';
  const currentDetail = detail?.asset?.id === selectedId && !detailError ? detail : null;

  useEffect(() => {
    let active = true;
    setLoading(true);
    setListError('');
    assetsApi.list({ category: category || undefined, status: status || undefined, offset, limit: PAGE_SIZE })
      .then((rows) => { if (active) setAssets(rows); })
      .catch((error) => { if (active) { setAssets([]); setListError(assetError(error)); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [category, status, offset, refresh]);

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
    Promise.all([assetsApi.get(selectedId), assetsApi.history(selectedId)])
      .then(([asset, history]) => { if (active) setDetail({ asset, history }); })
      .catch((error) => { if (active) { setDetail(null); setDetailError(assetError(error)); } })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [selectedId, refresh]);

  useEffect(() => { heading.current?.focus(); }, [selectedId, creating]);

  function reload() { setRefresh((value) => value + 1); }

  function openAsset(id) {
    setMode(null);
    setSelectedId(id);
    setDetailError('');
    setMutationError('');
    setNotice('');
    if (id === selectedId) reload();
  }

  function openMode(nextMode) {
    setMutationError('');
    setNotice('');
    setMode(nextMode);
  }

  async function mutate(body) {
    if (busy) return;
    if (['create', 'edit'].includes(mode) ? !canEdit : !canManage) return;
    setBusy(true);
    setMutationError('');
    setNotice('');
    try {
      if (mode === 'create') {
        const asset = await assetsApi.create(body);
        setSelectedId(asset.id);
      } else if (mode === 'edit') {
        await assetsApi.update(selectedId, body);
      } else if (mode === 'assign') {
        await assetsApi.assign(selectedId, body);
      } else if (mode === 'reassign') {
        await assetsApi.reassign(selectedId, body);
      } else if (mode === 'return') {
        await assetsApi.returnAsset(selectedId, body);
      }
      setMode(null);
      setNotice('Asset saved successfully.');
      setDetail(null);
      reload();
    } catch (error) {
      setMutationError(assetError(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="queue-heading">
        <div><h1>Asset inventory</h1><p className="muted">Browse equipment, check assignments and view lifecycle history.</p></div>
        {canEdit && <button type="button" disabled={busy} onClick={() => { setSelectedId(null); openMode('create'); }}>+ New asset</button>}
      </div>
      {notice && <p className="notice success inventory-notice" role="status">{notice}</p>}
      <div className={`queue-layout ${creating || selectedId !== null ? 'with-panel' : ''}`}>
        <section className="panel queue-panel" aria-label="Asset inventory" aria-busy={loading}>
          <div className="filter-bar asset-filters">
            <SelectField label="Category" value={category} options={CATEGORIES} placeholder="All categories" onChange={(value) => { setCategory(value); setOffset(0); }} />
            <SelectField label="Status" value={status} options={STATUSES} placeholder="All statuses" onChange={(value) => { setStatus(value); setOffset(0); }} />
            <button type="button" className="secondary" onClick={() => { setCategory(''); setStatus(''); setOffset(0); }}>Clear filters</button>
          </div>
          <div className="queue-toolbar">
            <span className="muted" role="status">{loading ? 'Loading assets…' : `${assets.length} asset${assets.length === 1 ? '' : 's'} on this page`}</span>
            <button type="button" className="text-button" onClick={reload} disabled={busy}>Refresh</button>
          </div>
          {listError ? <p className="notice error" role="alert">{listError}</p> : assets.length ? (
            <div className="table-scroll">
              <table className="ticket-table">
                <thead><tr><th>Asset</th><th>Category</th><th>Serial number</th><th>Status</th></tr></thead>
                <tbody>{assets.map((asset) => (
                  <tr key={asset.id} className={selectedId === asset.id ? 'selected' : ''}>
                    <td><button type="button" className="ticket-link" disabled={busy} onClick={() => openAsset(asset.id)}>{asset.name}</button><small className="muted">{asset.asset_tag}</small></td>
                    <td>{labelFor(asset.category)}</td><td>{asset.serial_number}</td><td><StatusBadge status={asset.status} /></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : !loading && <div className="queue-empty"><h3>No assets found</h3><p className="muted">Try changing the inventory filters.</p></div>}
          <div className="pagination">
            <button type="button" className="secondary" disabled={offset === 0 || loading} onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}>Previous</button>
            <span>Page {offset / PAGE_SIZE + 1}</span>
            <button type="button" className="secondary" disabled={assets.length < PAGE_SIZE || loading} onClick={() => setOffset((value) => value + PAGE_SIZE)}>Next</button>
          </div>
        </section>
        {(creating || selectedId !== null) && (
          <section className="panel ticket-panel" aria-labelledby="asset-detail-heading" aria-busy={busy || detailLoading}>
            <div className="panel-heading">
              <h2 id="asset-detail-heading" ref={heading} tabIndex={-1}>{creating ? 'New asset' : `Asset #${selectedId}`}</h2>
              <button type="button" className="secondary" disabled={busy} onClick={() => { setSelectedId(null); openMode(null); }}>Close</button>
            </div>
            {mutationError && <p className="notice error" role="alert">{mutationError}</p>}
            {creating && canEdit ? <AssetEditor asset={null} busy={busy} onSubmit={mutate} onCancel={() => openMode(null)} /> : <>
              {detailLoading && <p className="muted" role="status">Loading asset details…</p>}
              {detailError && <p className="notice error" role="alert">{detailError} <button type="button" className="text-button" onClick={reload}>Retry</button></p>}
              {currentDetail && <AssetDetails detail={currentDetail} canEdit={canEdit} canManage={canManage} mode={mode} busy={busy || detailLoading} onMode={openMode} onSubmit={mutate} />}
            </>}
          </section>
        )}
      </div>
    </>
  );
}
