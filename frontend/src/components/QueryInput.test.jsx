import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import QueryInput from './QueryInput';
import { SUGGESTED_QUESTIONS } from '../constants';

const MODELS = [
  { id: 'fast', provider: 'groq', model: 'groq/x', available: true },
  { id: 'smart', provider: 'gemini', model: 'gemini/y', available: true },
];

const setup = (props = {}) => {
  const onSubmit = vi.fn();
  render(<QueryInput onSubmit={onSubmit} sessionId="sid" companyName="Acme" models={MODELS} defaultModel="smart" {...props} />);
  return { onSubmit, question: screen.getByLabelText(/Ask about Acme/) };
};

describe('QueryInput', () => {
  it('selects the backend default model initially', () => {
    setup();
    expect(screen.getByRole('checkbox', { name: /smart/ })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: /fast/ })).not.toBeChecked();
  });

  it('falls back to the first model when no default is given', () => {
    setup({ defaultModel: null });
    expect(screen.getByRole('checkbox', { name: /fast/ })).toBeChecked();
  });

  it('submits the trimmed question with selected models', () => {
    const { onSubmit, question } = setup();
    fireEvent.change(question, { target: { value: '  What are the risks?  ' } });
    fireEvent.click(screen.getByRole('checkbox', { name: /fast/ }));
    fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
    expect(onSubmit).toHaveBeenCalledWith({ session_id: 'sid', query_text: 'What are the risks?', models: ['smart', 'fast'] });
  });

  it('validates empty question and empty model selection', () => {
    const { onSubmit, question } = setup();
    fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
    expect(screen.getByText('Please enter a question.')).toBeInTheDocument();
    fireEvent.change(question, { target: { value: 'q' } });
    fireEvent.click(screen.getByRole('checkbox', { name: /smart/ }));
    fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
    expect(screen.getByText('Please select at least one model.')).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('suggestion chips fill the question', () => {
    const { question } = setup();
    fireEvent.click(screen.getByText(SUGGESTED_QUESTIONS[1]));
    expect(question).toHaveValue(SUGGESTED_QUESTIONS[1]);
  });

  it('is disabled with a reason when the company has no ready documents', () => {
    setup({ disabledReason: 'Upload a document first.' });
    expect(screen.getByText('Upload a document first.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Ask/ })).toBeDisabled();
  });

  it('explains when no models are configured', () => {
    setup({ models: [] });
    expect(screen.getByText(/No models available/)).toBeInTheDocument();
  });

  it('submits with Cmd+Enter', () => {
    const { onSubmit, question } = setup();
    fireEvent.change(question, { target: { value: 'q' } });
    fireEvent.keyDown(question, { key: 'Enter', metaKey: true });
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it('shows loading state', () => {
    setup({ loading: true });
    expect(screen.getByText('Researching…')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Researching/ })).toBeDisabled();
  });
});
