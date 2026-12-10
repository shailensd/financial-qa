import { useEffect, useState } from 'react';
import './App.css';
import AgentTrace from './components/AgentTrace';
import AnswerText from './components/AnswerText';
import CitationList from './components/CitationList';
import CompanySidebar from './components/CompanySidebar';
import DocumentsPanel from './components/DocumentsPanel';
import QueryInput from './components/QueryInput';
import SentimentPanel from './components/SentimentPanel';
import SessionContext from './components/SessionContext';
import useCompanies from './hooks/useCompanies';
import useDocuments from './hooks/useDocuments';
import useModels from './hooks/useModels';
import useQuery from './hooks/useQuery';
import useSentiment from './hooks/useSentiment';
import useSession from './hooks/useSession';

/* ── Helpers ─────────────────────────────────────────────────────── */
function getConfidenceBadge(score) {
  if (score >= 0.8) return 'badge badge-green';
  if (score >= 0.5) return 'badge badge-yellow';
  return 'badge badge-red';
}

function IconDoc({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
      <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="9" y1="13" x2="15" y2="13" />
      <line x1="9" y1="17" x2="15" y2="17" />
    </svg>
  );
}

function IconChevron({ open, size = 14 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className={`chevron${open ? ' open' : ''}`}>
      <path d="M6 9l6 6 6-6" />
    </svg>
  );
}

/* ── Result Card ─────────────────────────────────────────────────── */
function ResultCard({ result }) {
  const [showCitations, setShowCitations] = useState(false);
  const [showTrace, setShowTrace] = useState(false);
  const [highlight, setHighlight] = useState(null);

  const hasCitations = result.citations?.length > 0;
  const onCite = (sid) => {
    if (!sid.startsWith('S')) return;
    setShowCitations(true);
    setHighlight(sid);
  };

  return (
    <div className="result-card animate-fade-in">
      <div className="result-card-header">
        <div className="model-name">
          {result.mode === 'research' && <span className="badge badge-cyan">Research brief</span>}
        </div>
        {!result.refusal_flag && result.confidence_score != null && (
          <span className={getConfidenceBadge(result.confidence_score)} title="How well the answer is grounded in its sources">
            {(result.confidence_score * 100).toFixed(0)}% grounded
          </span>
        )}
      </div>

      <div className="result-badges">
        {result.refusal_flag && <span className="badge badge-orange">Declined</span>}
        {result.repair_count > 0 && <span className="badge badge-orange">Self-corrected ×{result.repair_count}</span>}
        {result.latency_ms != null && <span className="badge badge-gray">{(result.latency_ms / 1000).toFixed(1)}s</span>}
      </div>

      <div className="result-body">
        <AnswerText text={result.response_text} onCite={onCite} />
      </div>

      {(hasCitations || result.agent_trace) && (
        <div className="result-footer">
          {hasCitations && (
            <button className={`expand-btn${showCitations ? ' active' : ''}`} onClick={() => setShowCitations((v) => !v)}>
              <IconDoc size={12} /> Sources ({result.citations.length}) <IconChevron open={showCitations} size={11} />
            </button>
          )}
          {result.agent_trace && (
            <button className={`expand-btn${showTrace ? ' active' : ''}`} onClick={() => setShowTrace((v) => !v)}>
              How it was answered <IconChevron open={showTrace} size={11} />
            </button>
          )}
        </div>
      )}

      {hasCitations && showCitations && (
        <div style={{ borderTop: '1px solid var(--border)' }}>
          <CitationList citations={result.citations} inline highlight={highlight} />
        </div>
      )}
      {result.agent_trace && showTrace && (
        <div style={{ borderTop: '1px solid var(--border)' }}>
          <AgentTrace
            agentTrace={{ ...result.agent_trace, repair_count: result.repair_count, models_used: result.models_used }}
            inline
          />
        </div>
      )}
    </div>
  );
}

/* ── Company workspace ───────────────────────────────────────────── */
function CompanyWorkspace({ company, onCompanyChanged, onAsked, noModels }) {
  const { sessionId } = useSession(company.id);
  const { submit, clear, loading, error, results } = useQuery();
  const docs = useDocuments(company.id, onCompanyChanged);
  const sentiment = useSentiment(company.id);
  const [tab, setTab] = useState(company.ready_document_count > 0 ? 'ask' : 'documents');

  useEffect(() => { clear(); }, [company.id, clear]);

  const readyCount = docs.documents.filter((d) => d.status === 'ready').length;
  const processing = docs.documents.some((d) => d.status === 'queued' || d.status === 'processing');
  let disabledReason = '';
  if (noModels) disabledReason = 'No LLM is configured: add an API key to backend/.env and restart the backend.';
  else if (!readyCount) disabledReason = processing ? 'Documents are still processing…' : 'Upload a document first.';

  const ask = async (payload) => {
    await submit({ ...payload, company_id: company.id });
    onAsked();
  };

  return (
    <>
      <div className="company-header">
        <div>
          <h1 className="company-title">{company.name}</h1>
          <div className="panel-subtitle">
            {company.ticker ? `${company.ticker} · ` : ''}{readyCount} document{readyCount === 1 ? '' : 's'} ready
            {sentiment.data?.label ? ` · news sentiment ${sentiment.data.label}` : ''}
          </div>
        </div>
        <div className="tabs" role="tablist">
          {[['ask', 'Ask'], ['documents', `Documents (${docs.documents.length})`], ['news', 'News & sentiment']].map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id} className={`tab${tab === id ? ' active' : ''}`} onClick={() => setTab(id)}>
              {label}
            </button>
          ))}
        </div>
      </div>

      {tab === 'ask' && (
        <>
          {sessionId && (
            <QueryInput
              onSubmit={ask}
              loading={loading}
              sessionId={sessionId}
              companyName={company.name}
              disabledReason={disabledReason}
            />
          )}
          {error && <div className="error-banner"><span>{error.message || 'An unexpected error occurred'}</span></div>}
          {loading && (
            <div className="loading-card">
              <div className="spinner" />
              <p style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
                Planning, searching the documents and checking the answer…
              </p>
            </div>
          )}
          {!loading && results.length > 0 && (
            <div className="results-grid">
              {results.map((r) => <ResultCard key={r.model} result={r} />)}
            </div>
          )}
          {!loading && results.length === 0 && !error && readyCount === 0 && (
            <div className="empty-state">
              <p style={{ fontSize: 14, color: 'var(--text-secondary)' }}>
                {processing ? 'Your documents are being processed. This takes a minute or two for large filings.' : 'No documents yet.'}
              </p>
              {!processing && <button className="submit-btn" onClick={() => setTab('documents')}>Upload documents</button>}
            </div>
          )}
        </>
      )}

      {tab === 'documents' && (
        <DocumentsPanel
          company={company}
          documents={docs.documents}
          uploads={docs.uploads}
          onUpload={docs.upload}
          onDelete={docs.remove}
          error={docs.error}
        />
      )}

      {tab === 'news' && (
        <SentimentPanel
          company={company}
          data={sentiment.data}
          loading={sentiment.loading}
          refreshing={sentiment.refreshing}
          error={sentiment.error}
          onRefresh={async () => { await sentiment.refresh(); onCompanyChanged(); }}
        />
      )}
    </>
  );
}

/* ── App ─────────────────────────────────────────────────────────── */
function App() {
  const companies = useCompanies();
  const { loaded: modelsLoaded, available, error: modelsError } = useModels();
  const [historyTick, setHistoryTick] = useState(0);

  return (
    <div className="app-layout">
      <header className="app-header">
        <div className="header-logo">
          <div className="logo-icon"><IconDoc size={16} /></div>
          <div>
            <div className="header-title">FinDoc Intelligence</div>
            <div className="header-subtitle">Research companies from their own filings and the news</div>
          </div>
        </div>
        <div className="header-spacer" />
      </header>

      <div className="app-body">
        <aside className="sidebar">
          <CompanySidebar
            companies={companies.companies}
            selectedId={companies.selected?.id ?? null}
            onSelect={companies.select}
            onAdd={companies.add}
            onDelete={companies.remove}
            loading={companies.loading}
          />
          {companies.selected && (
            <SessionContext key={companies.selected.id} companyId={companies.selected.id} autoRefresh={historyTick} />
          )}
        </aside>

        <main className="main-content">
          {(companies.error || modelsError) && (
            <div className="error-banner">
              <span>{(companies.error || modelsError).message}</span>
            </div>
          )}
          {companies.selected ? (
            <CompanyWorkspace
              key={companies.selected.id}
              company={companies.selected}
              onCompanyChanged={companies.refresh}
              onAsked={() => setHistoryTick((t) => t + 1)}
              noModels={modelsLoaded && available.length === 0}
            />
          ) : (
            !companies.loading && (
              <div className="empty-state">
                <div className="empty-icon"><IconDoc size={28} /></div>
                <p style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary)' }}>Research a company from its own documents</p>
                <p style={{ fontSize: 13, color: 'var(--text-muted)', maxWidth: 460 }}>
                  Add a company in the sidebar, upload its IPO prospectus, annual reports or other filings,
                  then ask questions. Every answer cites the passages it relies on, and recent news sentiment
                  is one click away.
                </p>
              </div>
            )
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
