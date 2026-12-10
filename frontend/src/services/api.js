import axios from 'axios';

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
});

/* ── Sign-in ───────────────────────────────────────────────────── */

// Set by AuthGate when Clerk sign-in is on: returns the current session token (refreshed by Clerk).
let tokenGetter = null;
export const setAuthTokenGetter = (fn) => { tokenGetter = fn; };

api.interceptors.request.use(async (config) => {
  const token = tokenGetter ? await tokenGetter() : null;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

/** `{provider: 'clerk' | null, publishable_key}`: whether the backend requires sign-in. */
export const getAuthConfig = async () => (await api.get('/auth/config')).data;

// Normalize errors to { message, status, data }
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const normalized = {
      message: 'An unexpected error occurred',
      status: error.response?.status || 500,
      data: error.response?.data || null,
    };
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') {
      normalized.message = detail;
    } else if (Array.isArray(detail) && detail[0]?.msg) {
      normalized.message = detail.map((d) => d.msg).join('; ');
    } else if (error.response?.data?.message) {
      normalized.message = error.response.data.message;
    } else if (error.message) {
      normalized.message = error.message;
    }
    if (error.code === 'ECONNABORTED') {
      normalized.message = 'Request timeout - the server took too long to respond';
    } else if (error.code === 'ERR_NETWORK') {
      normalized.message = 'Network error - unable to reach the server';
    }
    return Promise.reject(normalized);
  }
);

/* ── Query ─────────────────────────────────────────────────────── */

/**
 * @param {{session_id: string, company_id: number, query_text: string, models?: string[]}} payload
 */
export const submitQuery = async (payload) => (await api.post('/query', payload)).data;

export const getHistory = async (sessionId) =>
  (await api.get('/history', { params: { session_id: sessionId } })).data;

export const getLogs = async (sessionId = null) =>
  (await api.get('/logs', { params: sessionId ? { session_id: sessionId } : {} })).data;

/* ── System ────────────────────────────────────────────────────── */

export const checkHealth = async () => (await api.get('/health')).data;
export const getModels = async () => (await api.get('/models')).data;

/* ── Companies ─────────────────────────────────────────────────── */

export const listCompanies = async () => (await api.get('/companies')).data;
export const createCompany = async (body) => (await api.post('/companies', body)).data;
export const deleteCompany = async (id) => api.delete(`/companies/${id}`);

/* ── Documents ─────────────────────────────────────────────────── */

export const listDocuments = async (companyId) => (await api.get(`/companies/${companyId}/documents`)).data;
export const deleteDocument = async (id) => api.delete(`/documents/${id}`);

export const uploadDocument = async (companyId, file, { title, docType = 'other' } = {}, onProgress) => {
  const form = new FormData();
  form.append('file', file);
  form.append('doc_type', docType);
  if (title) form.append('title', title);
  const response = await api.post(`/companies/${companyId}/documents`, form, {
    onUploadProgress: (e) => onProgress?.(e.total ? e.loaded / e.total : 0),
  });
  return response.data;
};

/* ── News & sentiment ──────────────────────────────────────────── */

export const getSentiment = async (companyId) => (await api.get(`/companies/${companyId}/sentiment`)).data;
export const refreshNews = async (companyId) => (await api.post(`/companies/${companyId}/news/refresh`)).data;

/* ── Stock price ───────────────────────────────────────────────── */

export const getQuote = async (companyId) => (await api.get(`/companies/${companyId}/quote`)).data;

/* ── Saved answers ─────────────────────────────────────────────── */

export const listSavedAnswers = async (companyId) => (await api.get(`/companies/${companyId}/saved`)).data;
/** @param {{question: string, answer: object, asked_at?: string}} body */
export const saveAnswer = async (companyId, body) => (await api.post(`/companies/${companyId}/saved`, body)).data;
export const deleteSavedAnswer = async (id) => api.delete(`/saved/${id}`);

export default api;
