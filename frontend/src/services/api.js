const API_BASE = '/api';
const TOKEN_KEY = 'shopmate_token';

export const authStorage = {
  getToken: () => localStorage.getItem(TOKEN_KEY),
  setToken: (token) => localStorage.setItem(TOKEN_KEY, token),
  clearToken: () => localStorage.removeItem(TOKEN_KEY),
};

async function request(path, options = {}) {
  const token = authStorage.getToken();
  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'API request failed');
  }
  return res.json();
}

export const api = {
  register: async (payload) => {
    const data = await request('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    authStorage.setToken(data.access_token);
    return data.user;
  },
  login: async (email, password) => {
    const data = await request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    authStorage.setToken(data.access_token);
    return data.user;
  },
  getMe: () => request('/auth/me'),
  getUserCart: (userId) => request(`/users/${userId}/cart`),
  getUserOrders: (userId) => request(`/users/${userId}/orders`),
  addToCart: (userId, productId, quantity = 1) =>
    request(`/users/${userId}/cart/items`, {
      method: 'POST',
      body: JSON.stringify({ product_id: productId, quantity }),
    }),
  updateCartItem: (userId, productId, quantity) =>
    request(`/users/${userId}/cart/items/${productId}`, {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    }),
  placeOrder: (userId) =>
    request(`/users/${userId}/orders`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  getProducts: () => request('/products'),
  getSessions: (userId) => request(`/chat/sessions?user_id=${userId}`),
  createSession: (userId) =>
    request('/chat/sessions', {
      method: 'POST',
      body: JSON.stringify({ user_id: userId }),
    }),
  getSessionMessages: (sessionId, userId) =>
    request(`/chat/sessions/${sessionId}/messages?user_id=${userId}`),
  sendMessage: (userId, sessionId, message, history = null) =>
    request('/chat', {
      method: 'POST',
      body: JSON.stringify({
        user_id: userId,
        session_id: sessionId || null,
        message,
        ...(history ? { history } : {}),
      }),
    }),
  sendMessageStream: async (userId, sessionId, message, handlers = {}, history = null) => {
    const token = authStorage.getToken();
    const res = await fetch(`${API_BASE}/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({
        user_id: userId,
        session_id: sessionId || null,
        message,
        ...(history ? { history } : {}),
      }),
    });
    if (!res.ok || !res.body) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || 'Stream request failed');
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let finalData = null;

    const processChunk = (rawChunk) => {
      const line = rawChunk.trim();
      if (!line.startsWith('data:')) return;
      const payload = JSON.parse(line.slice(5).trim());
      if (payload.type === 'step' && handlers.onStep) {
        handlers.onStep(payload.step);
      } else if (payload.type === 'thought_delta' && handlers.onThoughtDelta) {
        handlers.onThoughtDelta(payload.delta);
      } else if (payload.type === 'content_delta' && handlers.onContentDelta) {
        handlers.onContentDelta(payload.delta);
      } else if (payload.type === 'final') {
        finalData = payload.data;
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
      const parts = buffer.split('\n\n');
      buffer = parts.pop() || '';
      for (const part of parts) {
        processChunk(part);
      }
    }
    if (buffer.trim()) {
      processChunk(buffer);
    }
    return finalData;
  },
};
