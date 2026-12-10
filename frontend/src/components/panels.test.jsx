import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import AnswerText from './AnswerText';
import CompanySidebar from './CompanySidebar';
import DocumentsPanel from './DocumentsPanel';
import SentimentPanel from './SentimentPanel';

const COMPANY = { id: 1, name: 'Acme Robotics', ticker: 'ACME', document_count: 1, ready_document_count: 1 };

describe('AnswerText', () => {
  it('renders citation chips and reports clicks', () => {
    const onCite = vi.fn();
    render(<AnswerText text={'Revenue grew 40% [S1, S2]. News is upbeat [N1].'} onCite={onCite} />);
    fireEvent.click(screen.getByRole('button', { name: 'S2' }));
    expect(onCite).toHaveBeenCalledWith('S2');
    expect(screen.getByRole('button', { name: 'N1' })).toBeInTheDocument();
  });

  it('renders bullets and bold without injecting HTML', () => {
    const { container } = render(<AnswerText text={'**Bull case**\n\n- one\n- <b>two</b>'} />);
    expect(screen.getByText('Bull case').tagName).toBe('STRONG');
    expect(container.querySelectorAll('li')).toHaveLength(2);
    expect(screen.getByText('<b>two</b>')).toBeInTheDocument();
  });
});

describe('AnswerText lists', () => {
  it('renders bullets that follow a heading line as a list', () => {
    const { container } = render(<AnswerText text={'**Amount raised**\n- Net proceeds $1.2B [S4]\n- Price $90\nClosing note.'} />);
    expect(container.querySelector('.answer-h')).toHaveTextContent('Amount raised');
    expect(container.querySelectorAll('li')).toHaveLength(2);
    expect(container.textContent).not.toContain('- Net');
    expect(screen.getByText('Closing note.')).toBeInTheDocument();
  });
});

describe('CompanySidebar', () => {
  it('lists companies and creates one', async () => {
    const onAdd = vi.fn().mockResolvedValue({});
    const onSelect = vi.fn();
    render(<CompanySidebar companies={[COMPANY]} selectedId={null} onSelect={onSelect} onAdd={onAdd} />);
    fireEvent.click(screen.getByText('Acme Robotics'));
    expect(onSelect).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getByRole('button', { name: /New company/ }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: ' Beta Corp ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create company' }));
    expect(onAdd).toHaveBeenCalledWith({ name: 'Beta Corp', ticker: null });
  });

  it('filters a long company list', () => {
    const many = ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo'].map((n, i) => ({ ...COMPANY, id: i + 1, name: n, ticker: null }));
    render(<CompanySidebar companies={many} selectedId={1} onSelect={vi.fn()} onAdd={vi.fn()} />);
    fireEvent.change(screen.getByLabelText('Filter companies'), { target: { value: 'ech' } });
    expect(screen.getByText('Echo')).toBeInTheDocument();
    expect(screen.queryByText('Alpha')).not.toBeInTheDocument();
  });
});

describe('DocumentsPanel', () => {
  const docs = [
    { id: 1, title: 'Acme S-1', doc_type: 'S-1', filename: 's1.pdf', size_bytes: 2_400_000, status: 'ready', progress: 1, page_count: 210, chunk_count: 900 },
    { id: 2, title: '10-K', doc_type: '10-K', filename: 'k.htm', size_bytes: 50_000, status: 'processing', progress: 0.4 },
    { id: 3, title: 'Broken', doc_type: 'other', filename: 'x.pdf', size_bytes: 10, status: 'failed', progress: 0, error: 'No text found' },
  ];

  it('shows status for each document', () => {
    render(<DocumentsPanel company={COMPANY} documents={docs} uploads={[]} onUpload={vi.fn()} onDelete={vi.fn()} />);
    expect(screen.getByText('Ready')).toBeInTheDocument();
    expect(screen.getByText('Processing 40%')).toBeInTheDocument();
    expect(screen.getByText('No text found')).toBeInTheDocument();
    const row = screen.getByText('Acme S-1').closest('tr');
    expect(row).toHaveTextContent('2.4 MB');
    expect(row).toHaveTextContent('210');
    expect(row).toHaveTextContent('900');
  });

  it('asks before deleting a document', async () => {
    const onDelete = vi.fn().mockResolvedValue();
    vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<DocumentsPanel company={COMPANY} documents={docs} uploads={[]} onUpload={vi.fn()} onDelete={onDelete} />);
    fireEvent.click(screen.getByLabelText('Delete Acme S-1'));
    await Promise.resolve();
    expect(onDelete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText('Delete Acme S-1'));
    await vi.waitFor(() => expect(onDelete).toHaveBeenCalledWith(1));
  });

  it('uploads selected files with the chosen type', () => {
    const onUpload = vi.fn();
    render(<DocumentsPanel company={COMPANY} documents={[]} uploads={[]} onUpload={onUpload} onDelete={vi.fn()} />);
    fireEvent.change(screen.getByLabelText('Document type'), { target: { value: '10-K' } });
    const file = new File(['x'], 'annual.pdf', { type: 'application/pdf' });
    fireEvent.change(screen.getByTestId('file-input'), { target: { files: [file] } });
    expect(onUpload).toHaveBeenCalledWith([file], { docType: '10-K', title: undefined });
  });
});

describe('SentimentPanel', () => {
  const data = {
    score: 0.42, label: 'positive', article_count: 3, positive: 2, neutral: 1, negative: 0,
    refreshed_at: '2026-12-01T10:00:00Z', summary: 'Strong IPO demand.',
    daily: [{ date: '2026-11-30', score: 0.5, count: 2 }, { date: '2026-12-01', score: 0.1, count: 1 }],
    articles: [{ id: 1, title: 'Acme IPO oversubscribed', url: 'https://example.com/a', source: 'Wire',
      published_at: '2026-12-01T09:00:00Z', sentiment_label: 'positive', sentiment_rationale: 'strong demand' }],
  };

  it('shows the aggregate, themes and articles', () => {
    render(<SentimentPanel company={COMPANY} data={data} onRefresh={vi.fn()} />);
    expect(screen.getByText(/\+0.42/)).toBeInTheDocument();
    expect(screen.getByText('Strong IPO demand.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Acme IPO oversubscribed' })).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('offers to fetch news when there is none', () => {
    const onRefresh = vi.fn();
    render(<SentimentPanel company={COMPANY} data={{ ...data, article_count: 0, articles: [] }} onRefresh={onRefresh} />);
    fireEvent.click(screen.getByRole('button', { name: 'Fetch news' }));
    expect(onRefresh).toHaveBeenCalled();
  });
});
