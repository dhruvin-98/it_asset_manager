import { useEffect, useState } from 'react';
import { API_BASE_URL, authApi, getToken, invalidateToken } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';

const MAX_RETRIES = 6;

function expiration(token) {
  try {
    const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    const seconds = JSON.parse(atob(payload)).exp;
    return Number.isFinite(seconds) ? seconds * 1000 : 0;
  } catch {
    return 0;
  }
}

// The backend accepts repeated ticket_id query parameters during the handshake.
export function useTicketSocket(ticketIds = []) {
  const { token, isAuthenticated } = useAuth();
  const subscription = [...new Set(ticketIds)].sort((a, b) => a - b).join(',');
  const [snapshot, setSnapshot] = useState(null);

  useEffect(() => {
    if (!token || !isAuthenticated) return;
    let stopped = false;
    let socket;
    let retryTimer;
    let heartbeat;
    let connectionTimer;
    let retries = 0;
    let openedAt = 0;
    const controller = new AbortController();
    const expiresAt = expiration(token);
    const active = () => !stopped && getToken() === token;
    const update = (state, event = null) => {
      if (active()) setSnapshot({ token, subscription, state, event });
    };
    const expire = () => {
      update('auth-required');
      invalidateToken(token);
      socket?.close();
    };
    if (expiresAt <= Date.now()) {
      expire();
      return;
    }
    const expiryTimer = setTimeout(expire, expiresAt - Date.now());

    async function reconnect(code) {
      if (!active()) return;
      if (code === 1008 || expiresAt <= Date.now()) {
        expire();
        return;
      }
      // Browsers hide HTTP handshake rejection details behind close code 1006.
      if (code === 1006) {
        try {
          await authApi.me({ accessToken: token, signal: controller.signal });
        } catch (error) {
          if (error.status === 401 || !active()) return;
        }
      }
      if (!active()) return;
      if (retries >= MAX_RETRIES) {
        update('disconnected');
        return;
      }
      update('reconnecting');
      const delay = Math.min(1000 * 2 ** retries++, 30000);
      retryTimer = setTimeout(connect, delay);
    }

    function connect() {
      if (!active()) return;
      if (expiresAt <= Date.now()) {
        expire();
        return;
      }
      update(retries ? 'reconnecting' : 'connecting');
      const url = new URL(API_BASE_URL + '/ws/tickets', window.location.origin);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      url.searchParams.set('token', token);
      for (const id of subscription ? subscription.split(',') : []) {
        url.searchParams.append('ticket_id', id);
      }
      openedAt = 0;
      socket = new WebSocket(url);
      connectionTimer = setTimeout(() => socket.close(), 10000);
      socket.onopen = () => {
        clearTimeout(connectionTimer);
        if (!active()) return;
        openedAt = Date.now();
        update('connected');
        heartbeat = setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send('ping');
        }, 20000);
      };
      socket.onmessage = ({ data }) => {
        if (!active()) return;
        try {
          const event = JSON.parse(data);
          if (event && typeof event.type === 'string' && event.type !== 'pong') update('connected', event);
        } catch {
          // Ignore malformed messages.
        }
      };
      socket.onclose = ({ code }) => {
        clearTimeout(connectionTimer);
        clearInterval(heartbeat);
        if (openedAt && Date.now() - openedAt >= 30000) retries = 0;
        reconnect(code);
      };
    }

    connect();
    return () => {
      stopped = true;
      controller.abort();
      clearTimeout(expiryTimer);
      clearTimeout(retryTimer);
      clearTimeout(connectionTimer);
      clearInterval(heartbeat);
      if (socket) {
        socket.onopen = socket.onmessage = socket.onclose = null;
        socket.close();
      }
    };
  }, [token, isAuthenticated, subscription]);

  const current = isAuthenticated && snapshot?.token === token && snapshot.subscription === subscription;
  return {
    connectionState: current ? snapshot.state : 'disconnected',
    latestEvent: current ? snapshot.event : null,
  };
}
