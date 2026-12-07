import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, ArrowDownToLine, ArrowLeft, ArrowRight, ArrowUpRight, Check, ChevronDown, CircleAlert,
  CloudUpload, Database, FileCheck2, FileSearch, FileSpreadsheet, FileText, Files, Fingerprint,
  History, Layers3, LoaderCircle, Menu, Search, ShieldCheck, Sparkles, X,
} from 'lucide-react';
import { DocumentDrawer } from './review';
import { api, bytes, dateText, statuses } from './shared';
import './style.css';

const ACCEPT = '.pdf,.jpg,.jpeg,.png,.tiff,.tif,.xlsx,.xls,.csv';
const INITIAL = { documents: [], counts: {}, total: 0 };
const ACTIVE_LABEL = 'Queued or processing';
const VIEWS = [
  { id: '', label: 'All documents', icon: Layers3 },
  { id: 'review', label: 'Needs review', icon: FileSearch },
  { id: 'failed', label: 'Failed jobs', icon: CircleAlert },
];

function App() {
  const [result, setResult] = useState(INITIAL);
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState('keyword');
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState(null);
  const [upload, setUpload] = useState({ busy: false, message: '', rejected: [] });
  const [error, setError] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [processor, setProcessor] = useState(null);
  const [dragging, setDragging] = useState(false);
  const dragDepth = useRef(0);
  const fileInput = useRef(null);
  const requestID = useRef(0);

  const refresh = useCallback(async () => {
    const generation = ++requestID.current;
    const parameters = new URLSearchParams({ q: query, mode, status, offset });
    try {
      const data = await api('/documents?' + parameters);
      if (generation === requestID.current) {
        setResult(data);
        setLoaded(true);
        setError('');
      }
    } catch (problem) {
      if (generation === requestID.current) {
        setLoaded(true);
        setError(problem.message);
      }
    }
  }, [query, mode, status, offset]);

  useEffect(() => {
    refresh();
    const interval = window.setInterval(refresh, 2400);
    return () => {
      window.clearInterval(interval);
      requestID.current += 1;
    };
  }, [refresh]);

  useEffect(() => {
    api('/health').then(({ mode }) => setProcessor(mode)).catch(() => setProcessor(null));
  }, []);

  async function submitFiles(files) {
    if (!files.length || upload.busy) return;
    if (files.length > 12 || files.reduce((size, file) => size + file.size, 0) > 64 * 1024 * 1024) {
      setUpload({ busy: false, message: 'Choose up to 12 files and 64 MiB per batch.', rejected: [], problem: true });
      return;
    }
    const data = new FormData();
    files.forEach((file) => data.append('files', file));
    setUpload({ busy: true, message: 'Uploading your files…', rejected: [] });
    try {
      const outcome = await api('/documents', { method: 'POST', body: data });
      const count = outcome.accepted.length;
      setUpload({ busy: false,
        message: count ? `${count} ${count === 1 ? 'file' : 'files'} added to the processing queue.` : 'No files were accepted.',
        rejected: outcome.rejected, problem: !count });
      if (count) {
        setStatus('');
        setOffset(0);
        setQuery('');
        setSearch('');
        refresh();
      }
    } catch (problem) {
      setUpload({ busy: false, message: problem.message, rejected: [], problem: true });
    }
  }

  function filter(value) {
    setStatus(value);
    setOffset(0);
    setNavOpen(false);
  }

  function drop(event) {
    event.preventDefault();
    dragDepth.current = 0;
    setDragging(false);
    submitFiles(Array.from(event.dataTransfer.files));
  }

  const { counts } = result;
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const active = (counts.queued ?? 0) + (counts.processing ?? 0);
  const page = Math.floor(offset / 25) + 1;
  const pages = Math.max(1, Math.ceil(result.total / 25));
  const cards = [
    { label: 'Total documents', value: total, icon: Files, tone: 'blue', hint: 'In this workspace', filter: '' },
    { label: 'Processing', value: active, icon: Activity, tone: 'mint', hint: `${counts.queued ?? 0} waiting in queue`, filter: 'active' },
    { label: 'Needs review', value: counts.review ?? 0, icon: FileSearch, tone: 'amber', hint: 'Validation or duplicate flags', filter: 'review' },
    { label: 'Ready', value: counts.ready ?? 0, icon: FileCheck2, tone: 'violet', hint: 'Passed validation', filter: 'ready' },
  ];
  const filterLabel = VIEWS.find((view) => view.id === status)?.label ?? (status === 'active' ? ACTIVE_LABEL : statuses[status]?.label);

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to workspace</a>
      <aside className={`sidebar ${navOpen ? 'open' : ''}`}>
        <div className="brand"><span className="brand-mark"><Fingerprint size={25} /></span><span>Ledger<span>Lens</span></span></div>
        <div className="side-rule" />
        <p className="side-label">Workspace</p>
        <nav aria-label="Workspace">
          {VIEWS.map(({ id, label, icon: Icon }) => (
            <button type="button" key={id} onClick={() => filter(id)} className={status === id ? 'current' : ''} aria-current={status === id ? 'page' : undefined}>
              <Icon size={17} /><span>{label}</span>
              {id && counts[id] > 0 && <span className="nav-count">{counts[id]}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom"><div className="side-rule" /><div className="side-privacy"><ShieldCheck size={19} /><span><strong>{processor === 'gemini' ? 'Gemini enabled' : 'Local workspace'}</strong><small>{processor === 'gemini' ? 'Text may be sent to Gemini' : 'Processing stays on this server'}</small></span></div></div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="crumb"><button className="icon-button menu-button" aria-label="Toggle workspace navigation" aria-expanded={navOpen} onClick={() => setNavOpen(!navOpen)}><Menu size={22} /></button><span>Workspace</span><span className="slash">/</span><strong>Documents</strong></div>
          <span className={`system ${error ? 'offline' : ''}`}><i />{error ? 'Connection interrupted' : active ? 'Processing documents' : loaded ? 'System online' : 'Connecting'}</span>
        </header>
        <main id="main">
          <section className="page-heading">
            <div><h1>Document workspace</h1><p>Turn business documents into structured, verifiable invoice data.</p></div>
            <button type="button" className="button primary heading-upload" onClick={() => fileInput.current.click()} disabled={upload.busy}><CloudUpload size={18} /> Upload files</button>
          </section>

          <section className="stat-grid" aria-label="Workspace overview">
            {cards.map(({ label, value, icon: Icon, tone, hint, filter: valueFilter }) => (
              <div key={label} className="stat">
                <div className="stat-top"><span className={`stat-icon ${tone}`}><Icon size={18} /></span><button type="button" className="stat-link" onClick={() => filter(valueFilter)} aria-label={`Show ${label.toLowerCase()}`}><ArrowUpRight size={16} /></button></div>
                <div className="stat-number">{value.toLocaleString()}</div>
                <div className="stat-label">{label}</div>
                <div className="stat-hint">{hint}</div>
              </div>
            ))}
          </section>

          <section className={`upload-zone ${dragging ? 'dragging' : ''}`} aria-labelledby="drop-title"
            onDragEnter={(event) => { event.preventDefault(); dragDepth.current += 1; setDragging(true); }}
            onDragOver={(event) => event.preventDefault()}
            onDragLeave={(event) => { event.preventDefault(); dragDepth.current -= 1; if (dragDepth.current <= 0) setDragging(false); }}
            onDrop={drop}>
            <span className="upload-icon"><CloudUpload size={24} /></span>
            <div className="upload-text"><h2 id="drop-title">Drop documents here</h2><p>PDF, JPG, PNG, TIFF, Excel or CSV · Up to 25 MiB per file</p></div>
            <button className="button secondary" type="button" onClick={() => fileInput.current.click()} disabled={upload.busy}>
              {upload.busy ? <LoaderCircle className="spin" size={16} /> : <ArrowDownToLine size={16} />} Browse files
            </button>
            <input ref={fileInput} type="file" multiple accept={ACCEPT} hidden onChange={(event) => { submitFiles(Array.from(event.target.files)); event.target.value = ''; }} />
          </section>
          <div aria-live="polite">
            {upload.message && <div className={`notice ${upload.problem ? 'problem' : ''}`}>
              {upload.problem ? <CircleAlert size={17} /> : upload.busy ? <LoaderCircle className="spin" size={17} /> : <Check size={17} />}
              <div><strong>{upload.message}</strong>{upload.rejected.length > 0 && <ul>{upload.rejected.map(({ name, error }, index) => <li key={index}>{name} · {error}</li>)}</ul>}</div>
              {!upload.busy && <button type="button" className="icon-button" aria-label="Dismiss upload message" onClick={() => setUpload({ busy: false, message: '', rejected: [] })}><X size={17} /></button>}
            </div>}
          </div>

          <section className="library" aria-labelledby="library-title">
            <div className="library-head"><div className="library-title"><h2 id="library-title">Documents</h2><span>{result.total}</span></div>
              <form className="searchbar" onSubmit={(event) => { event.preventDefault(); setQuery(search.trim()); setOffset(0); }}>
                <div className="search-input"><Search size={16} /><input type="search" value={search} aria-label="Search documents" placeholder="Search documents…" maxLength={160}
                  onChange={(event) => { setSearch(event.target.value); if (!event.target.value) { setQuery(''); setOffset(0); } }} /></div>
                <div className="select-wrap mode-select">{mode === 'semantic' && <Sparkles size={14} />}<select value={mode} aria-label="Search mode" onChange={(event) => { setMode(event.target.value); setOffset(0); }}>
                  <option value="keyword">Keyword</option><option value="semantic">Related concepts</option></select><ChevronDown size={13} /></div>
                <button type="submit" className="button small" aria-label="Run search"><ArrowRight size={16} /></button>
              </form>
            </div>
            <div className="library-filter"><span>{filterLabel || 'All documents'}{query && <> · Results for “{query}”</>}</span>
              <div className="select-wrap"><select aria-label="Filter by status" value={status} onChange={(event) => filter(event.target.value)}>
                <option value="">All statuses</option><option value="active">{ACTIVE_LABEL}</option>{Object.entries(statuses).map(([value, data]) => <option key={value} value={value}>{data.label}</option>)}
              </select><ChevronDown size={13} /></div>
            </div>
            {error ? <div className="empty-state" role="alert"><CircleAlert size={26} /><h3>Documents unavailable</h3><p>{error}</p><button className="button secondary" onClick={refresh}>Try again</button></div>
              : !loaded ? <div className="empty-state" role="status"><LoaderCircle className="spin" size={26} /><h3>Loading documents</h3></div>
              : !result.documents.length ? <div className="empty-state"><span className="empty-icon">{query || status ? <FileSearch size={24} /> : <Database size={24} />}</span>
                <h3>{query || status ? 'No matching documents' : 'Your documents will appear here'}</h3>
                <p>{query || status ? 'Try another search or clear the filters.' : 'Upload an invoice or spreadsheet to start extracting information.'}</p>
                {(query || status) && <button type="button" className="button secondary" onClick={() => { filter(''); setSearch(''); setQuery(''); }}>Clear filters</button>}
              </div>
              : <div className="table-wrap"><table><thead><tr><th scope="col">File name</th><th scope="col">Status</th><th scope="col">First invoice</th><th scope="col">Records</th><th scope="col">Uploaded</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
                <tbody>{result.documents.map((doc) => {
                  const spreadsheet = ['.xls', '.xlsx', '.csv'].includes(doc.extension);
                  return <tr key={doc.id}><th scope="row"><button type="button" className="file-button" onClick={() => setSelected(doc.id)}><span className={`file-icon ${spreadsheet ? 'mint' : 'blue'}`}>{spreadsheet ? <FileSpreadsheet size={18} /> : <FileText size={18} />}</span><span><strong>{doc.name}</strong><small>{doc.extension.slice(1).toUpperCase()} · {bytes(doc.size)}</small></span></button></th>
                    <td><span className={`badge ${doc.status}`}><i />{statuses[doc.status].label}</span>
                      {doc.status === 'processing' && doc.progress_total > 1 && <small className="cell-note">Page {doc.progress_done} of {doc.progress_total}</small>}
                      {doc.issue_count > 0 && <small className="cell-note">{doc.issue_count} validation {doc.issue_count === 1 ? 'flag' : 'flags'}</small>}</td>
                    <td className="invoice-cell">{doc.number || doc.total ? <><strong>{doc.number || 'No number'}</strong><small>{[doc.supplier, doc.total && `${doc.total} ${doc.currency || ''}`.trim()].filter(Boolean).join(' · ')}</small></> : '—'}</td>
                    <td>{doc.record_count || '—'}</td><td><time dateTime={doc.created}>{dateText(doc.created)}</time></td>
                    <td><button type="button" className="icon-button row-open" aria-label={`Open ${doc.name}`} onClick={() => setSelected(doc.id)}><ArrowUpRight size={17} /></button></td></tr>;
                })}</tbody></table></div>}
            {pages > 1 && <div className="pagination"><button className="button secondary" disabled={page <= 1} onClick={() => setOffset(offset - 25)}><ArrowLeft size={15} /> Previous</button><span>Page {page} of {pages}</span><button className="button secondary" disabled={page >= pages} onClick={() => setOffset(offset + 25)}>Next <ArrowRight size={15} /></button></div>}
          </section>
          <footer><History size={14} /> Status refreshes automatically</footer>
        </main>
      </div>
      {selected && <DocumentDrawer id={selected} close={() => setSelected(null)} open={setSelected} refresh={refresh} />}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
