import { describe, test, expect, beforeEach, afterEach } from 'vitest';
import api, * as client from './api.js';

const ok = (data, status = 200) => ({ data, status, statusText: 'OK', headers: {}, config: {} });

describe('API client', () => {
  let calls;
  let reply;
  const originalAdapter = api.defaults.adapter;

  beforeEach(() => {
    calls = [];
    reply = () => ok({});
    api.defaults.adapter = async (config) => {
      calls.push(config);
      const res = reply(config);
      if (res.status >= 400) {
        const err = new Error('Request failed');
        err.response = res;
        throw err;
      }
      return { ...res, config };
    };
  });
  afterEach(() => { api.defaults.adapter = originalAdapter; });

  test('adds the session token when sign-in is on, and nothing otherwise', async () => {
    await client.listCompanies();
    expect(calls[0].headers.Authorization).toBeUndefined();

    client.setAuthTokenGetter(async () => 'jwt-123');
    try {
      await client.listCompanies();
      expect(calls[1].headers.Authorization).toBe('Bearer jwt-123');
    } finally {
      client.setAuthTokenGetter(null);
    }

    client.setAuthTokenGetter(async () => null);   // signed out mid-request: no header
    await client.listCompanies();
    expect(calls[2].headers.Authorization).toBeUndefined();
    client.setAuthTokenGetter(null);
  });

  test('getAuthConfig', async () => {
    reply = () => ok({ provider: 'clerk', publishable_key: 'pk_test_x' });
    expect(await client.getAuthConfig()).toEqual({ provider: 'clerk', publishable_key: 'pk_test_x' });
    expect(calls[0].url).toBe('/auth/config');
  });

  test('uses localhost:8000 by default', () => {
    expect(api.defaults.baseURL).toMatch(/localhost:8000/);
  });

  test('submitQuery posts company-scoped payload', async () => {
    reply = () => ok({ results: [] });
    await client.submitQuery({ session_id: 's', company_id: 3, query_text: 'q', models: ['fast'] });
    expect(calls[0].method).toBe('post');
    expect(calls[0].url).toBe('/query');
    expect(JSON.parse(calls[0].data)).toEqual({ session_id: 's', company_id: 3, query_text: 'q', models: ['fast'] });
  });

  test('company and document endpoints', async () => {
    reply = () => ok([]);
    await client.listCompanies();
    await client.createCompany({ name: 'Acme' });
    await client.listDocuments(5);
    await client.deleteDocument(7);
    await client.getSentiment(5);
    await client.refreshNews(5);
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'get /companies', 'post /companies', 'get /companies/5/documents', 'delete /documents/7',
      'get /companies/5/sentiment', 'post /companies/5/news/refresh',
    ]);
  });

  test('uploadDocument sends multipart form with type and title', async () => {
    reply = () => ok({ id: 1 }, 202);
    const file = new File(['hello'], 's1.txt', { type: 'text/plain' });
    await client.uploadDocument(2, file, { title: 'S-1', docType: 'S-1' });
    const form = calls[0].data;
    expect(calls[0].url).toBe('/companies/2/documents');
    expect(form).toBeInstanceOf(FormData);
    expect(form.get('doc_type')).toBe('S-1');
    expect(form.get('title')).toBe('S-1');
    expect(form.get('file').name).toBe('s1.txt');
  });

  test('normalizes FastAPI error detail', async () => {
    reply = () => ({ status: 409, data: { detail: 'Already uploaded' }, headers: {}, config: {} });
    await expect(client.listCompanies()).rejects.toMatchObject({ status: 409, message: 'Already uploaded' });
  });

  test('normalizes validation error lists', async () => {
    reply = () => ({ status: 422, data: { detail: [{ msg: 'field required' }, { msg: 'bad type' }] }, headers: {}, config: {} });
    await expect(client.getModels()).rejects.toMatchObject({ status: 422, message: 'field required; bad type' });
  });
});
