import { useEffect, useState } from 'react';
import './App.css';
import AnswerCard from './components/AnswerCard';
import CompanySidebar from './components/CompanySidebar';
import DocumentsPanel from './components/DocumentsPanel';
import ErrorBoundary from './components/ErrorBoundary';
import { FeedbackProvider, useConfirm, useToast } from './components/Feedback';
import {
  IconAlert, IconBuilding, IconChat, IconDoc, IconLogo, IconMenu, IconMoon, IconNews, IconSun, IconTrash,
} from './components/Icons';
import PriceTag from './components/PriceTag';
import QueryInput from './components/QueryInput';
import SentimentPanel from './components/SentimentPanel';
import SavedAnswers from './components/SavedAnswers';
import useCompanies from './hooks/useCompanies';
import useDocuments from './hooks/useDocuments';
import useModels from './hooks/useModels';
import useQuery from './hooks/useQuery';
import useQuote from './hooks/useQuote';
import useSavedAnswers from './hooks/useSavedAnswers';
import useSentiment from './hooks/useSentiment';
import useSession from './hooks/useSession';
import useTheme from './hooks/useTheme';
import { AccountMenu } from './components/AuthGate';
import { capitalize, formatNumber, formatRelative, formatScore, sentimentTone } from './lib/format';

/* ── KPI strip ───────────────────────────────────────────────────── */
function Kpis({ documents, sentiment, loaded }) {
  if (!loaded) {
    return (
      <section className="kpis" aria-label="Company overview" aria-busy="true">
        {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 92 }} />)}
      </section>
    );
  }
  const ready = documents.filter((d) => d.status === 'ready');
  const pages = ready.reduce((n, d) => n + (d.page_count || 0), 0);
  const passages = ready.reduce((n, d) => n + (d.chunk_count || 0), 0);
  const hasNews = sentiment?.article_count > 0;
  const tone = sentimentTone(sentiment?.label);

  return (
    <section className="kpis" aria-label="Company overview">
      <div className="kpi">
        <div className="kpi-label">Documents</div>
        <div className="kpi-value">{ready.length}<span className="kpi-sub">of {documents.length} ready</span></div>
        <div className="kpi-sub">Searchable filings</div>
      </div>
      <div className="kpi">
        <div className="kpi-label">Indexed</div>
        <div className="kpi-value">{formatNumber(passages)}</div>
        <div className="kpi-sub">passages from {formatNumber(pages)} pages</div>
      </div>
      <div className="kpi">
        <div className="kpi-label">News sentiment</div>
        <div className={`kpi-value tone-${hasNews ? tone : 'neutral'}`}>
          {hasNews ? capitalize(sentiment.label) : '—'}
          {hasNews && sentiment.score != null && <span className="kpi-sub num">{formatScore(sentiment.score)}</span>}
        </div>
        <div className="kpi-sub">{hasNews ? 'Recency-weighted, −1 to +1' : 'Not fetched yet'}</div>
      </div>
      <div className="kpi">
        <div className="kpi-label">Articles</div>
        <div className="kpi-value">{hasNews ? sentiment.article_count : '—'}</div>
        <div className="kpi-sub">{sentiment?.refreshed_at ? `Updated ${formatRelative(sentiment.refreshed_at)}` : 'No news stored'}</div>
      </div>
    </section>
  );
}

/* ── Research tab ────────────────────────────────────────────────── */
function Research({ company, sessionId, query, saved, savedKeys, setSavedKeys, disabledReason, readyCount, docsLoaded, processing, goToDocuments }) {
  const { submit, loading, error, history } = query;
  const thread = [...history].reverse(); // newest first
  const toast = useToast();

  const ask = (payload) => submit({ ...payload, company_id: company.id });

  // An answer in this thread counts as saved while its saved copy still exists.
  const savedIdFor = (key) => {
    const id = savedKeys[key];
    return id && saved.items.some((s) => s.id === id) ? id : null;
  };

  const toggleSave = async (key, entry, result) => {
    const id = savedIdFor(key);
    try {
      if (id) {
        await saved.remove(id);
        toast.info('Removed from saved answers');
      } else {
        const s = await saved.save({ question: entry.query_text, answer: result, askedAt: entry.timestamp });
        setSavedKeys((m) => ({ ...m, [key]: s.id }));
        toast.success('Answer saved');
      }
    } catch (err) {
      toast.error(err.message || 'Could not update saved answers');
    }
  };

  return (
    <div className="research">
      <div className="research-main">
        {sessionId && (
          <QueryInput
            onSubmit={ask}
            loading={loading}
            sessionId={sessionId}
            companyName={company.name}
            disabledReason={disabledReason}
          />
        )}

        {error && (
          <div className="alert" role="alert">
            <IconAlert />
            <div><strong>The question could not be answered.</strong> {error.message || 'An unexpected error occurred.'}</div>
          </div>
        )}

        {loading && (
          <div className="card answer" aria-live="polite" aria-busy="true">
            <div className="thinking">
              <span className="spinner" />
              <span className="thinking-steps">Planning the research, searching {company.name}&apos;s documents and checking every figure…</span>
            </div>
            <div className="thinking-lines">
              <div className="skeleton" style={{ width: '92%' }} />
              <div className="skeleton" style={{ width: '86%' }} />
              <div className="skeleton" style={{ width: '64%' }} />
            </div>
          </div>
        )}

        {thread.map((entry) => entry.results.map((r) => {
          const key = `${entry.timestamp}-${r.model}`;
          return (
            <AnswerCard
              key={key}
              question={entry.query_text}
              askedAt={entry.timestamp}
              result={r}
              saved={Boolean(savedIdFor(key))}
              onToggleSave={() => toggleSave(key, entry, r)}
            />
          );
        }))}

        {!loading && thread.length === 0 && !error && docsLoaded && readyCount === 0 && (
          <div className="empty-state">
            <div className="empty-icon"><IconDoc size={22} /></div>
            <h2>{processing ? 'Indexing your documents' : 'Add a document to start researching'}</h2>
            <p>
              {processing
                ? 'Large filings take a minute or two to read and index. You can ask questions as soon as one is ready.'
                : `Upload ${company.name}'s prospectus, annual report or other filings. Answers come only from those documents and cite every passage they use.`}
            </p>
            {!processing && <button type="button" className="btn btn-primary" onClick={goToDocuments}>Upload documents</button>}
          </div>
        )}
      </div>

      <aside className="research-side" aria-label="Research context">
        <SavedAnswers items={saved.items} loading={saved.loading} error={saved.error} onRemove={saved.remove} />
        <div className="card rail-card">
          <div className="rail-title">How answers work</div>
          <p className="rail-note">
            Each question is planned, answered only from your documents and recent news, then checked: every figure must
            match a cited passage. <span className="cite-chip">S1</span> marks a document passage,{' '}
            <span className="cite-chip cite-N">N1</span> news and <span className="cite-chip cite-C">C1</span> a calculation.
          </p>
        </div>
      </aside>
    </div>
  );
}

/* ── Company workspace ───────────────────────────────────────────── */
const TABS = [
  { id: 'ask', label: 'Research', icon: IconChat },
  { id: 'documents', label: 'Documents', icon: IconDoc },
  { id: 'news', label: 'News & sentiment', icon: IconNews },
];

function CompanyWorkspace({ company, onCompanyChanged, onDelete, noModels }) {
  const { sessionId } = useSession(company.id);
  const query = useQuery();
  const docs = useDocuments(company.id, onCompanyChanged);
  const sentiment = useSentiment(company.id);
  const saved = useSavedAnswers(company.id);
  const quote = useQuote(company.id, Boolean(company.ticker));
  const [savedKeys, setSavedKeys] = useState({}); // thread answer key -> saved answer id
  const toast = useToast();
  const confirm = useConfirm();
  const [tab, setTab] = useState(company.ready_document_count > 0 ? 'ask' : 'documents');

  const readyCount = docs.documents.filter((d) => d.status === 'ready').length;
  const processing = docs.documents.some((d) => d.status === 'queued' || d.status === 'processing');
  let disabledReason = '';
  if (noModels) disabledReason = 'No LLM is configured: add an API key to backend/.env and restart the backend.';
  else if (!docs.loaded) disabledReason = 'Loading documents…';
  else if (!readyCount) disabledReason = processing ? 'Documents are still processing…' : 'Upload a document first.';

  const deleteCompany = async () => {
    const ok = await confirm({
      title: `Delete ${company.name}?`,
      message: 'This permanently removes the company with all its documents, news and question history. It cannot be undone.',
      confirmLabel: 'Delete permanently',
      danger: true,
    });
    if (!ok) return;
    try {
      await onDelete(company.id);
      toast.success(`${company.name} deleted`);
    } catch (err) {
      toast.error(err.message || 'Could not delete the company');
    }
  };

  const onTabKey = (e) => {
    const i = TABS.findIndex((t) => t.id === tab);
    let next = -1;
    if (e.key === 'ArrowRight') next = (i + 1) % TABS.length;
    if (e.key === 'ArrowLeft') next = (i + TABS.length - 1) % TABS.length;
    if (next < 0) return;
    e.preventDefault();
    setTab(TABS[next].id);
    document.getElementById(`tab-${TABS[next].id}`)?.focus();
  };

  return (
    <>
      <header className="page-header">
        <div>
          <div className="page-title-row">
            <h1 className="page-title">{company.name}</h1>
            {company.ticker && <span className="ticker-chip">{company.ticker}</span>}
          </div>
          <p className="page-subtitle">Research workspace · added {formatRelative(company.created_at)}</p>
        </div>
        <div className="page-actions">
          {company.ticker && (
            <PriceTag
              quote={quote.data}
              error={quote.error}
              loading={quote.loading}
              refreshing={quote.refreshing}
              onRefresh={quote.refresh}
            />
          )}
          <button type="button" className="btn btn-ghost" onClick={deleteCompany}>
            <IconTrash size={14} /> Delete company
          </button>
        </div>
      </header>

      <Kpis documents={docs.documents} sentiment={sentiment.data} loaded={docs.loaded && !sentiment.loading} />

      <div className="tabs" role="tablist" aria-label="Workspace sections" onKeyDown={onTabKey}>
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            id={`tab-${id}`}
            type="button"
            role="tab"
            aria-selected={tab === id}
            aria-controls={`panel-${id}`}
            tabIndex={tab === id ? 0 : -1}
            className="tab"
            onClick={() => setTab(id)}
          >
            <Icon size={15} />
            {label}
            {id === 'documents' && <span className="tab-count">{docs.documents.length}</span>}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        <ErrorBoundary area="this section" key={tab}>
          {tab === 'ask' && (
            <Research
              company={company}
              sessionId={sessionId}
              query={query}
              saved={saved}
              savedKeys={savedKeys}
              setSavedKeys={setSavedKeys}
              disabledReason={disabledReason}
              readyCount={readyCount}
              docsLoaded={docs.loaded}
              processing={processing}
              goToDocuments={() => setTab('documents')}
            />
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
              onRefresh={async () => {
                const result = await sentiment.refresh();
                if (result) toast.success('News refreshed');
                onCompanyChanged();
              }}
            />
          )}
        </ErrorBoundary>
      </div>
    </>
  );
}

/* ── Welcome (no companies yet) ──────────────────────────────────── */
function Welcome() {
  return (
    <div className="empty-state welcome">
      <div className="empty-icon"><IconBuilding size={22} /></div>
      <h2>Research a company from its own documents</h2>
      <p>Grounded answers from the filings you upload, with every figure traced to its source, plus a read on recent news.</p>
      <ol className="steps">
        <li className="step"><span className="step-num">1</span><h3>Add a company</h3><p>Use “New company” in the sidebar. A ticker improves news coverage.</p></li>
        <li className="step"><span className="step-num">2</span><h3>Upload filings</h3><p>S-1, 10-K, annual reports or decks: PDF, HTML or text.</p></li>
        <li className="step"><span className="step-num">3</span><h3>Ask questions</h3><p>Cited answers, checked figures and news sentiment.</p></li>
      </ol>
    </div>
  );
}

/* ── App shell ───────────────────────────────────────────────────── */
function Shell() {
  const companies = useCompanies();
  const { loaded: modelsLoaded, available, error: modelsError } = useModels();
  const { theme, toggle } = useTheme();
  const [navOpen, setNavOpen] = useState(false);

  const noModels = modelsLoaded && available.length === 0;
  const loadError = companies.error || modelsError;

  useEffect(() => {
    if (!navOpen) return undefined;
    // Escape closes the drawer, unless a dialog is open on top of it (the dialog handles that press).
    const onKey = (e) => e.key === 'Escape' && !document.querySelector('[role="dialog"]') && setNavOpen(false);
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [navOpen]);

  return (
    <div className="app">
      <a href="#main" className="skip-link">Skip to content</a>

      <header className="topbar">
        <button type="button" className="icon-btn topbar-menu" aria-label="Open companies" onClick={() => setNavOpen(true)}>
          <IconMenu size={18} />
        </button>
        <a href="/" className="brand" aria-label="FinDoc Intelligence home">
          <IconLogo size={28} />
          <span>
            <span className="brand-name">FinDoc Intelligence</span>
            <span className="brand-tag"> · Company research</span>
          </span>
        </a>
        <div className="topbar-spacer" />
        {modelsLoaded && (
          <span className="status-pill" title={noModels ? 'No LLM API key configured' : `Models: ${available.map((m) => m.id).join(', ')}`}>
            <span className={`status-dot${noModels ? ' warn' : ''}`} />
            <span className="status-text">
              {noModels ? 'No model configured' : `${available.length} model${available.length === 1 ? '' : 's'} online`}
            </span>
          </span>
        )}
        <button
          type="button"
          className="icon-btn"
          onClick={toggle}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Light theme' : 'Dark theme'}
        >
          {theme === 'dark' ? <IconSun size={17} /> : <IconMoon size={17} />}
        </button>
        <AccountMenu />
      </header>

      <div className="shell">
        {navOpen && <div className="sidebar-scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />}
        <aside className={`sidebar${navOpen ? ' open' : ''}`} aria-label="Companies">
          <CompanySidebar
            companies={companies.companies}
            selectedId={companies.selected?.id ?? null}
            onSelect={(id) => { companies.select(id); setNavOpen(false); }}
            onAdd={companies.add}
            loading={companies.loading}
          />
        </aside>

        <main id="main" className="main" tabIndex={-1}>
          <div className="main-inner">
            {loadError && (
              <div className="alert" role="alert">
                <IconAlert />
                <div>
                  <strong>Can&apos;t reach the research service.</strong>{' '}
                  {loadError.message} Check that the backend is running, then reload.
                </div>
              </div>
            )}
            {companies.loading && !companies.companies.length && (
              <div aria-busy="true" aria-label="Loading">
                <div className="skeleton" style={{ width: 260, height: 28 }} />
                <div className="kpis" style={{ marginTop: 20 }}>
                  {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 84 }} />)}
                </div>
              </div>
            )}
            {companies.selected ? (
              <CompanyWorkspace
                key={companies.selected.id}
                company={companies.selected}
                onCompanyChanged={companies.refresh}
                onDelete={companies.remove}
                noModels={noModels}
              />
            ) : (
              !companies.loading && !companies.error && <Welcome />
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

function App() {
  return (
    <FeedbackProvider>
      <ErrorBoundary area="the app">
        <Shell />
      </ErrorBoundary>
    </FeedbackProvider>
  );
}

export default App;
