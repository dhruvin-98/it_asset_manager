import { useEffect, useState } from 'react';
import { ApiError, holidaysApi } from '../api/client.js';

const defaultYear = new Date().getUTCFullYear();
const dateFormat = new Intl.DateTimeFormat(undefined, {
  weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
});

function calendarStatus(calendar) {
  if (!calendar.data_available) return ['Unavailable', 'error', 'No holiday data is available for this calendar. Try again later.'];
  if (calendar.source === 'fallback') return ['Cached fallback', 'warning', 'The holiday provider is unavailable. Previously cached dates are displayed.'];
  return ['Available', 'success', 'Calendar data is available from the provider or its fresh cache.'];
}

export default function HolidaysView() {
  const [year, setYear] = useState(String(defaultYear));
  const [country, setCountry] = useState('DE');
  const [query, setQuery] = useState({ year: defaultYear, country_code: 'DE' });
  const [calendar, setCalendar] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [validation, setValidation] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    setCalendar(null);
    holidaysApi.list(query)
      .then((result) => { if (active) setCalendar(result); })
      .catch((failure) => {
        if (active) setError(failure instanceof ApiError && failure.status === 422
          ? 'Enter a valid year and two-letter country code.'
          : 'Unable to fetch the holiday calendar. Please try again.');
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [query]);

  function submit(event) {
    event.preventDefault();
    const parsedYear = Number(year);
    const countryCode = country.trim().toUpperCase();
    if (!Number.isInteger(parsedYear) || parsedYear < 1 || parsedYear > 9999 || !/^[A-Z]{2}$/.test(countryCode)) {
      setValidation('Enter a year from 1 to 9999 and a two-letter country code.');
      return;
    }
    setValidation('');
    setCountry(countryCode);
    setQuery({ year: parsedYear, country_code: countryCode });
  }

  const availability = calendar ? calendarStatus(calendar) : null;

  return (
    <>
      <div className="queue-heading">
        <div><h1>Holiday calendar</h1><p className="muted">Public holidays by country and year.</p></div>
      </div>
      <section className="panel queue-panel" aria-label="Holiday calendar" aria-busy={loading}>
        <form className="filter-bar holiday-filters" onSubmit={submit}>
          <label>Year<input type="number" required min="1" max="9999" step="1" value={year} onChange={(event) => setYear(event.target.value)} /></label>
          <label>Country code<input required pattern="[A-Za-z]{2}" maxLength={2} value={country} onChange={(event) => setCountry(event.target.value.toUpperCase())} placeholder="DE" /></label>
          <button type="submit">Load calendar</button>
        </form>
        {validation && <p className="notice error" role="alert">{validation}</p>}
        <div className="queue-toolbar">
          <span className="muted" role="status">{loading ? 'Loading holiday calendar…' : `${query.country_code} · ${query.year}`}</span>
          <button type="button" className="text-button" onClick={() => setQuery({ ...query })}>Refresh</button>
        </div>
        {error && <p className="notice error" role="alert">{error}</p>}
        {calendar && (
          <>
            <div className={`notice holiday-status ${availability[1]}`} role="status">
              <strong>{availability[0]}</strong><span>{availability[2]}</span>
            </div>
            {calendar.data_available && calendar.holidays.length > 0 && (
              <div className="table-scroll">
                <table className="ticket-table holiday-table">
                  <thead><tr><th>Date</th><th>Holiday</th><th>Coverage</th><th>Type</th></tr></thead>
                  <tbody>{calendar.holidays.map((holiday, index) => (
                    <tr key={`${holiday.date}-${holiday.name}-${index}`}>
                      <td className="holiday-date">{dateFormat.format(new Date(`${holiday.date}T00:00:00Z`))}</td>
                      <td><strong>{holiday.name}</strong>{holiday.local_name !== holiday.name && <small className="muted">{holiday.local_name}</small>}</td>
                      <td>{holiday.is_global ? 'Nationwide' : <><span>Regional</span>{holiday.counties?.length > 0 && <small className="muted">{holiday.counties.join(', ')}</small>}</>}</td>
                      <td>{holiday.types.join(', ')}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
            {calendar.data_available && calendar.holidays.length === 0 && <div className="queue-empty"><h3>No holidays listed</h3><p className="muted">This calendar is available but contains no holiday records.</p></div>}
          </>
        )}
      </section>
    </>
  );
}
