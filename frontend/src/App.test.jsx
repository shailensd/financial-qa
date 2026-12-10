import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import App from './App';
import * as api from './services/api';

vi.mock('./services/api');

const COMPANY = { id: 1, name: 'Acme Robotics', ticker: 'ACME', document_count: 1, ready_document_count: 1 };
const READY_DOC = { id: 10, title: 'Acme S-1', doc_type: 'S-1', filename: 's1.pdf', size_bytes: 1000, status: 'ready', progress: 1 };

const RESULT = {
  model: 'fast',
  models_used: { planner: 'quick', answer: 'fast' },
  mode: 'research',
  response_text: 'Revenue grew 40% [S1].',
  confidence_score: 0.9,
  refusal_flag: false,
  repair_count: 0,
  latency_ms: 1500,
  citations: [{ chunk_id: 5, chunk_text: 'Revenue grew 40% year over year.', source_id: 'S1', document_title: 'Acme S-1', page_number: 3 }],
  agent_trace: { plan: [{ tool: 'LOOKUP', inputs: { query: 'revenue' } }], tool_results: [], critic_verdict: 'approved' },
};

beforeEach(() => {
  localStorage.clear();
  vi.mocked(api.getModels).mockResolvedValue({ routing: { answer: ['fast'] }, models: [{ id: 'fast', provider: 'groq', model: 'groq/x', available: true }] });
  vi.mocked(api.listCompanies).mockResolvedValue([COMPANY]);
  vi.mocked(api.listDocuments).mockResolvedValue([READY_DOC]);
  vi.mocked(api.getSentiment).mockResolvedValue({ article_count: 0, articles: [], daily: [] });
  vi.mocked(api.getHistory).mockResolvedValue({ turns: [] });
  vi.mocked(api.submitQuery).mockResolvedValue({ results: [RESULT] });
});

describe('App', () => {
  it('shows the onboarding state when there are no companies', async () => {
    vi.mocked(api.listCompanies).mockResolvedValue([]);
    render(<App />);
    expect(await screen.findByText('Research a company from its own documents')).toBeInTheDocument();
  });

  it('opens the first company and asks a company-scoped question', async () => {
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Acme Robotics' })).toBeInTheDocument();
    const question = await screen.findByLabelText(/Ask about Acme Robotics/);
    await waitFor(() => expect(screen.getByRole('button', { name: /Ask/ })).not.toBeDisabled());

    fireEvent.change(question, { target: { value: 'How fast is revenue growing?' } });
    fireEvent.click(screen.getByRole('button', { name: /Ask/ }));

    await waitFor(() => expect(api.submitQuery).toHaveBeenCalled());
    expect(api.submitQuery.mock.calls[0][0]).toMatchObject({ company_id: 1, query_text: 'How fast is revenue growing?' });
    expect(api.submitQuery.mock.calls[0][0]).not.toHaveProperty('models');
    expect(api.submitQuery.mock.calls[0][0].session_id).toBe(localStorage.getItem('session_id:1'));

    expect(await screen.findByText('Research brief')).toBeInTheDocument();
    expect(screen.queryByText(/Answered by/)).not.toBeInTheDocument();
    // Clicking the [S1] chip opens the cited passage.
    fireEvent.click(screen.getByRole('button', { name: 'S1' }));
    expect(await screen.findByText('Revenue grew 40% year over year.')).toBeInTheDocument();

    // Which model handled each step lives in the trace, not the answer header.
    fireEvent.click(screen.getByRole('button', { name: /How it was answered/ }));
    fireEvent.click(screen.getByRole('button', { name: /Agent Trace/ }));
    expect(screen.getByText('Planning the searches')).toBeInTheDocument();
    expect(screen.getByText('quick')).toBeInTheDocument();
    expect(screen.getByText('Writing the answer').nextSibling).toHaveTextContent('fast');
  });

  it('shows query errors', async () => {
    vi.mocked(api.submitQuery).mockRejectedValue({ message: 'Model unavailable' });
    render(<App />);
    const question = await screen.findByLabelText(/Ask about/);
    await waitFor(() => expect(screen.getByRole('button', { name: /Ask/ })).not.toBeDisabled());
    fireEvent.change(question, { target: { value: 'q' } });
    fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
    expect(await screen.findByText('Model unavailable')).toBeInTheDocument();
  });

  it('starts on the documents tab when nothing is uploaded', async () => {
    vi.mocked(api.listCompanies).mockResolvedValue([{ ...COMPANY, document_count: 0, ready_document_count: 0 }]);
    vi.mocked(api.listDocuments).mockResolvedValue([]);
    render(<App />);
    expect(await screen.findByText('No documents yet.')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Documents (0)' })).toHaveAttribute('aria-selected', 'true');
  });

  it('explains when no LLM is configured', async () => {
    vi.mocked(api.getModels).mockResolvedValue({ routing: {}, models: [{ id: 'fast', available: false }] });
    render(<App />);
    expect(await screen.findByText(/No LLM is configured/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Ask/ })).toBeDisabled();
  });
});
