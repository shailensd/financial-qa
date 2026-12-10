import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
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

const QUOTE = {
  symbol: 'ACME', price: 1234.5, change: -2.25, change_percent: -0.18, open: 1236, high: 1240.1, low: 1230,
  previous_close: 1236.75, as_of: '2026-12-09T21:00:00Z', source: 'finnhub',
};

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.mocked(api.getModels).mockResolvedValue({ routing: { answer: ['fast'] }, models: [{ id: 'fast', provider: 'groq', model: 'groq/x', available: true }] });
  vi.mocked(api.listCompanies).mockResolvedValue([COMPANY]);
  vi.mocked(api.listDocuments).mockResolvedValue([READY_DOC]);
  vi.mocked(api.getSentiment).mockResolvedValue({ article_count: 0, articles: [], daily: [] });
  vi.mocked(api.getHistory).mockResolvedValue({ turns: [] });
  vi.mocked(api.submitQuery).mockResolvedValue({ results: [RESULT] });
  vi.mocked(api.listSavedAnswers).mockResolvedValue([]);
  vi.mocked(api.saveAnswer).mockImplementation(async (companyId, body) => ({
    id: 77, company_id: companyId, created_at: new Date().toISOString(), ...body,
  }));
  vi.mocked(api.deleteSavedAnswer).mockResolvedValue({});
  vi.mocked(api.getQuote).mockResolvedValue(QUOTE);
});

async function askQuestion(text = 'How fast is revenue growing?') {
  const question = await screen.findByLabelText(/Ask about/);
  await waitFor(() => expect(screen.getByRole('button', { name: /Ask/ })).not.toBeDisabled());
  fireEvent.change(question, { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
  return screen.findByRole('heading', { name: text });
}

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
    expect(screen.getByRole('tab', { name: /^Documents/ })).toHaveAttribute('aria-selected', 'true');
  });

  it('confirms in a dialog before deleting a company', async () => {
    vi.mocked(api.deleteCompany).mockResolvedValue({});
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Delete company/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete Acme Robotics?' });
    expect(dialog).toHaveTextContent('cannot be undone');
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(api.deleteCompany).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Delete company/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Delete permanently' }));
    await waitFor(() => expect(api.deleteCompany).toHaveBeenCalledWith(1));
  });

  it('keeps earlier answers in the thread, newest first', async () => {
    vi.mocked(api.submitQuery)
      .mockResolvedValueOnce({ results: [RESULT] })
      .mockResolvedValueOnce({ results: [{ ...RESULT, mode: undefined, response_text: 'Margins are 20% [S1].' }] });
    render(<App />);
    const question = await screen.findByLabelText(/Ask about/);
    await waitFor(() => expect(screen.getByRole('button', { name: /Ask/ })).not.toBeDisabled());
    for (const q of ['First question?', 'Second question?']) {
      fireEvent.change(question, { target: { value: q } });
      fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
      expect(await screen.findByRole('heading', { name: q })).toBeInTheDocument();
    }
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);
    expect(headings.indexOf('Second question?')).toBeLessThan(headings.indexOf('First question?'));
  });

  it('toggles the colour theme and remembers it', async () => {
    render(<App />);
    const before = document.documentElement.getAttribute('data-theme') || 'light';
    fireEvent.click(await screen.findByRole('button', { name: /Switch to (dark|light) theme/ }));
    const after = document.documentElement.getAttribute('data-theme');
    expect(after).not.toBe(before);
    expect(localStorage.getItem('theme')).toBe(after);
  });

  it('saves an answer, lists it under Saved answers and unsaves it', async () => {
    render(<App />);
    expect(await screen.findByText(/Nothing saved yet/)).toBeInTheDocument();
    await askQuestion();

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.saveAnswer).toHaveBeenCalled());
    const [companyId, body] = api.saveAnswer.mock.calls[0];
    expect(companyId).toBe(1);
    expect(body.question).toBe('How fast is revenue growing?');
    expect(body.answer).toMatchObject({ response_text: 'Revenue grew 40% [S1].', citations: RESULT.citations });
    expect(body.asked_at).toBeTruthy();

    const savedBtn = await screen.findByRole('button', { name: 'Saved' });
    expect(savedBtn).toHaveAttribute('aria-pressed', 'true');
    const panel = screen.getByRole('region', { name: /Saved answers/ });
    expect(within(panel).getByText('How fast is revenue growing?')).toBeInTheDocument();

    fireEvent.click(savedBtn);
    await waitFor(() => expect(api.deleteSavedAnswer).toHaveBeenCalledWith(77));
    expect(await screen.findByRole('button', { name: 'Save' })).toBeInTheDocument();
    expect(within(panel).queryByText('How fast is revenue growing?')).not.toBeInTheDocument();
  });

  it('opens a saved answer from the panel with its sources, and removes it after confirming', async () => {
    vi.mocked(api.listSavedAnswers).mockResolvedValue([{
      id: 5, company_id: 1, question: 'What are the risks?', asked_at: '2026-12-01T10:00:00Z',
      created_at: '2026-12-01T10:05:00Z', answer: { ...RESULT, response_text: 'Competition is the main risk [S1].' },
    }]);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /What are the risks\?/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Saved answer' });
    expect(within(dialog).getByText(/Competition is the main risk/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'S1' }));
    expect(await within(dialog).findByText('Revenue grew 40% year over year.')).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole('button', { name: 'Saved' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(api.deleteSavedAnswer).toHaveBeenCalledWith(5));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(screen.getByText(/Nothing saved yet/)).toBeInTheDocument();
  });

  it('explains when no LLM is configured', async () => {
    vi.mocked(api.getModels).mockResolvedValue({ routing: {}, models: [{ id: 'fast', available: false }] });
    render(<App />);
    expect(await screen.findByText(/No LLM is configured/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Ask/ })).toBeDisabled();
  });
});

describe('Dialogs', () => {
  it('keeps focus in the field being typed in', async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /New company/ }));
    const name = await screen.findByLabelText('Name');
    const ticker = screen.getByLabelText(/Ticker/);
    ticker.focus();
    fireEvent.change(ticker, { target: { value: 'ab' } });
    fireEvent.change(ticker, { target: { value: 'abc' } });
    expect(document.activeElement).toBe(ticker);
    expect(ticker).toHaveValue('ABC');
    expect(name).toHaveValue('');
  });
});

describe('Stock price', () => {
  it('shows the price, day change and range, and refreshes on demand', async () => {
    render(<App />);
    const tag = await screen.findByLabelText('ACME stock price');
    expect(tag).toHaveTextContent('$1,234.50');
    expect(tag).toHaveTextContent('−2.25 (−0.18%)');
    expect(tag).toHaveTextContent('$1,230.00–$1,240.10');
    expect(within(tag).getByText(/−2.25/).closest('.price-change')).toHaveClass('tone-negative');
    expect(api.getQuote).toHaveBeenCalledWith(1);

    vi.mocked(api.getQuote).mockResolvedValueOnce({ ...QUOTE, price: 1240, change: 3.25, change_percent: 0.26 });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh stock price' }));
    await waitFor(() => expect(tag).toHaveTextContent('$1,240.00'));
    expect(tag).toHaveTextContent('+3.25 (+0.26%)');
  });

  it('does not ask for a price when the company has no ticker', async () => {
    vi.mocked(api.listCompanies).mockResolvedValue([{ ...COMPANY, ticker: null }]);
    render(<App />);
    await screen.findByRole('heading', { name: 'Acme Robotics' });
    expect(api.getQuote).not.toHaveBeenCalled();
    expect(screen.queryByLabelText(/stock price/)).not.toBeInTheDocument();
  });

  it('explains when no price key is configured', async () => {
    vi.mocked(api.getQuote).mockRejectedValue({ status: 503, message: 'need key' });
    render(<App />);
    expect(await screen.findByText('Add FINNHUB_API_KEY to show the stock price.')).toBeInTheDocument();
  });

  it('shows the provider error with a retry for other failures', async () => {
    vi.mocked(api.getQuote).mockRejectedValueOnce({ status: 404, message: "No price found for ticker 'ACME'." });
    render(<App />);
    expect(await screen.findByText(/No price found for ticker/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Retry loading the stock price' }));
    expect(await screen.findByLabelText('ACME stock price')).toHaveTextContent('$1,234.50');
  });
});
