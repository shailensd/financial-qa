import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import QueryInput from './QueryInput';
import { SUGGESTED_QUESTIONS } from '../constants';

const setup = (props = {}) => {
  const onSubmit = vi.fn();
  render(<QueryInput onSubmit={onSubmit} sessionId="sid" companyName="Acme" {...props} />);
  return { onSubmit, question: screen.getByLabelText(/Ask about Acme/) };
};

describe('QueryInput', () => {
  it('submits the trimmed question without choosing a model', () => {
    const { onSubmit, question } = setup();
    fireEvent.change(question, { target: { value: '  What are the risks?  ' } });
    fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
    expect(onSubmit).toHaveBeenCalledWith({ session_id: 'sid', query_text: 'What are the risks?' });
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('validates an empty question', () => {
    const { onSubmit } = setup();
    fireEvent.click(screen.getByRole('button', { name: /Ask/ }));
    expect(screen.getByText('Please enter a question.')).toBeInTheDocument();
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
