import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { API_BASE_URL, authApi, getToken, invalidateToken } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';

const MAX_RETRIES = 6;
const CONNECT_TIMEOUT = 10000;
const PING_INTERVAL = 20000;
const PONG_TIMEOUT = 10000;
const EXPIRED_NOTICE = 'Your session has expired. Sign in again to resume live updates.';
const UNAUTHORIZED_NOTICE = 'Your session is no longer authorized. Sign in again to continue.';

let authNotice = '';
let noticeVersion = 0;
const noticeListeners = new Set();

function setAuthNotice(message) {
  if (authNotice === message) return;
  authNotice = message;
  noticeListeners.forEach((listener) => listener());
}

function subscribeNotice(listener) {
  noticeListeners.add(listener);
  return () => noticeListeners.delete(listener);
}

function getAuthNotice() {
  return authNotice;
}

// The sign-in screen remains subscribed after the authenticated shell unmounts.
export function useSocketAuthNotice() {
  return useSyncExternalStore(subscribeNotice, getAuthNotice);
}

export function clearSocketAuthNotice() {
  noticeVersion += 1;
  setAuthNotice('');
}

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
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    if (!token || !isAuthenticated) return;
    let stopped = false;
    let socket;
    let retryTimer;
    let heartbeat;
    let connectionTimer;
    let pongTimer;
    let retries = 0;
    let openedAt = 0;
    const controller = new AbortController();
    const expiresAt = expiration(token);
    const sessionNoticeVersion = noticeVersion;
    const active = () => !stopped && getToken() === token;
    const publishAuthNotice = () => {
      if (sessionNoticeVersion === noticeVersion) {
        setAuthNotice(expiresAt <= Date.now() ? EXPIRED_NOTICE : UNAUTHORIZED_NOTICE);
      }
    };
    const update = (state, event = undefined) => {
      if (!active()) return;
      setSnapshot((previous) => ({
        token, subscription, retryKey, state,
        event: event !== undefined ? event : (
          previous?.token === token && previous.subscription === subscription && previous.retryKey === retryKey
            ? previous.event : null
        ),
      }));
    };
    const disposeSocket = () => {
      clearTimeout(connectionTimer);
      clearInterval(heartbeat);
      clearTimeout(pongTimer);
      if (socket) {
        socket.onopen = socket.onmessage = socket.onclose = null;
        socket.close();
        socket = null;
      }
    };
    const expire = () => {
      if (!active()) return;
      update('auth_expired', null);
      clearTimeout(retryTimer);
      disposeSocket();
      publishAuthNotice();
      invalidateToken(token);
    };
    if (expiresAt <= Date.now()) {
      expire();
      return;
    }
    const expiryTimer = setTimeout(expire, expiresAt - Date.now());

    async function scheduleRetry(code) {
      if (!active()) return;
      if (code === 1008 || expiresAt <= Date.now()) {
        expire();
        return;
      }
      update('reconnecting');
      // Browsers hide HTTP handshake rejection details behind close code 1006.
      if (code === 1006) {
        try {
          await authApi.me({ accessToken: token, signal: controller.signal });
        } catch (error) {
          if (error.status === 401) {
            if (!getToken()) {
              publishAuthNotice();
              setSnapshot({ token, subscription, retryKey, state: 'auth_expired', event: null });
            }
            return;
          }
          if (!active()) return;
        }
      }
      if (!active()) return;
      if (retries >= MAX_RETRIES) {
        update('disconnected');
        return;
      }
      const delay = Math.min(1000 * 2 ** retries++, 30000);
      retryTimer = setTimeout(connect, delay);
    }

    function connectionLost(code) {
      if (!active()) return;
      disposeSocket();
      if (openedAt && Date.now() - openedAt >= 30000) retries = 0;
      scheduleRetry(code);
    }

    function connect() {
      if (!active()) return;
      if (expiresAt <= Date.now()) {
        expire();
        return;
      }
      update(retries ? 'reconnecting' : 'connecting');
      try {
        const url = new URL(API_BASE_URL + '/ws/tickets', window.location.origin);
        url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
        url.searchParams.set('token', token);
        for (const id of subscription ? subscription.split(',') : []) {
          url.searchParams.append('ticket_id', id);
        }
        socket = new WebSocket(url);
      } catch {
        update('disconnected');
        return;
      }
      openedAt = 0;
      connectionTimer = setTimeout(() => connectionLost(1006), CONNECT_TIMEOUT);
      socket.onopen = () => {
        clearTimeout(connectionTimer);
        if (!active()) return;
        openedAt = Date.now();
        update('connected');
        heartbeat = setInterval(() => {
          if (socket?.readyState !== WebSocket.OPEN) return;
          try {
            socket.send('ping');
            pongTimer = setTimeout(() => connectionLost(1006), PONG_TIMEOUT);
          } catch {
            connectionLost(1006);
          }
        }, PING_INTERVAL);
      };
      socket.onmessage = ({ data }) => {
        if (!active()) return;
        try {
          const event = JSON.parse(data);
          if (event?.type === 'pong') clearTimeout(pongTimer);
          else if (event && typeof event.type === 'string') update('connected', event);
        } catch {
          // Ignore malformed messages.
        }
      };
      socket.onclose = ({ code }) => connectionLost(code);
    }

    connect();
    return () => {
      stopped = true;
      controller.abort();
      clearTimeout(expiryTimer);
      clearTimeout(retryTimer);
      disposeSocket();
    };
  }, [token, isAuthenticated, subscription, retryKey]);

  const current = isAuthenticated && snapshot?.token === token && snapshot.subscription === subscription && snapshot.retryKey === retryKey;
  const connectionState = current ? snapshot.state : isAuthenticated ? 'connecting'
    : !token && snapshot?.state === 'auth_expired' ? 'auth_expired' : 'disconnected';
  const reconnect = useCallback(() => {
    if (connectionState === 'disconnected' && isAuthenticated && getToken() === token) {
      setRetryKey((previous) => previous + 1);
    }
  }, [connectionState, isAuthenticated, token]);

  return {
    connectionState,
    latestEvent: current ? snapshot.event : null,
    reconnect,
  };
}
