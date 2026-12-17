import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

function SystemHealth() {
  const [health, setHealth] = useState({
    backend: 'Checking',
    database: 'Checking',
    environment: '—',
    tone: 'loading',
  })

  useEffect(() => {
    const controller = new AbortController()

    async function checkHealth() {
      try {
        const response = await fetch('/health', {
          cache: 'no-store',
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        })
        if (response.status === 503) {
          setHealth({
            backend: 'Reachable',
            database: 'Unavailable',
            environment: '—',
            tone: 'error',
          })
          return
        }
        if (!response.ok) {
          throw new Error('Health endpoint returned an error')
        }

        const result = await response.json()
        if (result.status !== 'ok' || result.database !== 'connected') {
          throw new Error('Unexpected health response')
        }
        setHealth({
          backend: 'Online',
          database: 'Connected',
          environment: result.env,
          tone: 'success',
        })
      } catch {
        if (!controller.signal.aborted) {
          setHealth({
            backend: 'Unavailable',
            database: 'Unknown',
            environment: '—',
            tone: 'error',
          })
        }
      }
    }

    checkHealth()
    return () => controller.abort()
  }, [])

  return (
    <main className="panel">
      <header>
        <p className="project">IT Asset Management</p>
        <h1>System health</h1>
      </header>
      <div role="status" aria-atomic="true">
        <dl className={health.tone}>
          <div><dt>FastAPI backend</dt><dd>{health.backend}</dd></div>
          <div><dt>PostgreSQL database</dt><dd>{health.database}</dd></div>
          <div><dt>Environment</dt><dd>{health.environment}</dd></div>
        </dl>
      </div>
    </main>
  )
}

createRoot(document.getElementById('root')).render(<SystemHealth />)
