import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowUpRight, CircleAlert, Clock3, Download, FileSpreadsheet, FileText, GitCompare, LoaderCircle, Pencil, Plus,
  RotateCcw, X,
} from 'lucide-react';
import { api, bytes, dateText, statuses } from './shared';

const FIELDS = {
  number: 'Invoice number', date: 'Invoice date', supplier: 'Supplier', customer: 'Customer',
  currency: 'Currency', subtotal: 'Subtotal', tax: 'Tax', total: 'Total',
};
const ITEMS = { description: 'Description', quantity: 'Quantity', unit_price: 'Unit price', amount: 'Amount' };
const COMPARED = { ...FIELDS, line_items: 'Line items' };
const blank = (value) => value === null || value === undefined || String(value).trim() === '';

// Values the server could not normalize are stored empty; tell the reviewer which ones.
function unreadable(draft, saved) {
  if (!saved) return [];
  const fields = Object.keys(FIELDS).filter((key) => !blank(draft[key]) && blank(saved[key])).map((key) => FIELDS[key]);
  const items = draft.line_items.some((item, index) => Object.keys(ITEMS).some((key) =>
    !blank(item[key]) && blank(saved.line_items[index]?.[key])));
  return items ? [...fields, 'some line item values'] : fields;
}

export function DocumentDrawer({ id, close, open, refresh }) {
  const dialog = useRef(null);
  const closeButton = useRef(null);
  const [doc, setDoc] = useState(null);
  const [tab, setTab] = useState('invoice');
  const [recordId, setRecordId] = useState(null);
  const [draft, setDraft] = useState(null);
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');
  const [warning, setWarning] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const previous = document.activeElement;
    dialog.current.showModal();
    closeButton.current.focus();
    return () => previous?.focus();
  }, []);

  useEffect(() => {
    let mounted = true;
    let running = false;
    async function load() {
      if (running || draft || busy) return;
      running = true;
      try {
        const data = await api('/documents/' + id);
        if (mounted) { setDoc(data); setError(''); }
      } catch (problem) {
        if (mounted) setError(problem.message);
      } finally {
        running = false;
      }
    }
    load();
    const handle = window.setInterval(load, 2600);
    return () => { mounted = false; window.clearInterval(handle); };
  }, [id, draft, busy]);

  function openMatch(target) {
    setDraft(null);
    setRecordId(null);
    setFeedback('');
    setError('');
    setWarning('');
    setDoc(null);
    setTab('invoice');
    open(target);
  }

  async function retry() {
    setBusy(true);
    setFeedback('');
    try {
      await api('/documents/' + id + '/retry', { method: 'POST' });
      setDoc({ ...doc, status: 'queued', error: null });
      setFeedback('The file was added back to the queue.');
      refresh();
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  const record = doc?.records.find((item) => item.id === recordId) ?? doc?.records[0];
  const flagged = new Set(record?.issues.map((issue) => issue.field).filter(Boolean));
  const spreadsheet = ['.xls', '.xlsx', '.csv'].includes(doc?.extension);
  const progress = doc?.status === 'processing' && doc.progress_total > 1 ? doc : null;

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const revised = await api(`/documents/${id}/invoices/${record.id}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ invoice: draft, version: record.version }),
      });
      setDoc(revised);
      const dropped = unreadable(draft, revised.records.find((item) => item.id === record.id)?.invoice);
      setDraft(null);
      setFeedback('Correction saved. Validation is up to date.');
      setWarning(dropped.length ? `These values were not valid and were left empty: ${dropped.join(', ')}. Use numbers like 1250.00 and dates like 2026-03-17.` : '');
      refresh();
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  function updateItem(index, key, value) {
    setDraft({ ...draft, line_items: draft.line_items.map((item, position) =>
      position === index ? { ...item, [key]: value } : item) });
  }

  return <dialog className="drawer" ref={dialog} onCancel={(event) => { event.preventDefault(); close(); }} aria-labelledby="drawer-title">
    <div className="drawer-head">
      <span className={`file-icon ${spreadsheet ? 'mint' : 'blue'}`}>{spreadsheet ? <FileSpreadsheet size={19} /> : <FileText size={19} />}</span>
      <div><h2 id="drawer-title">{doc?.name || 'Document details'}</h2>{doc && <p>{doc.extension.slice(1).toUpperCase()} · {bytes(doc.size)} · {dateText(doc.created, true)}</p>}</div>
      <button ref={closeButton} className="icon-button" type="button" aria-label="Close document details" onClick={close}><X size={22} /></button>
    </div>
    {doc && <div className="drawer-tabs" role="group" aria-label="Document view">
      {Object.entries({ invoice: 'Invoice review', text: 'Extracted text', history: 'History' }).map(([value, label]) =>
        <button key={value} type="button" aria-pressed={tab === value} onClick={() => setTab(value)}>{label}</button>)}
    </div>}
    <div className="drawer-body">
      {error && <p className="drawer-alert" role="alert"><CircleAlert size={17} /> {error}</p>}
      {feedback && <p className="drawer-alert success" role="status">{feedback}</p>}
      {warning && <p className="drawer-alert" role="alert"><CircleAlert size={17} /> {warning}</p>}
      {!doc && !error && <p role="status"><LoaderCircle className="spin" size={16} /> Loading document…</p>}
      {doc && tab === 'history' && <ol className="timeline">{doc.events.map((event, index) => <li key={index}><Clock3 size={16} /><div><strong>{event.action}</strong><span>{dateText(event.happened_at, true)}</span>{event.detail && <p>{event.detail}</p>}</div></li>)}</ol>}
      {doc && tab === 'text' && <><h3>Extracted text</h3>{doc.text_preview ? <pre>{doc.text_preview}</pre> : <p>Text will appear after processing.</p>}</>}
      {doc && tab === 'invoice' && <>
        <div className="record-toolbar">
          <div><span className={`badge ${doc.status}`}><i />{statuses[doc.status].label}</span>
            {doc.duration_ms !== null && <span className="duration">{(doc.duration_ms / 1000).toFixed(2)} s processing</span>}</div>
          {doc.records.length > 0 && <a className="button secondary" href={`/api/documents/${id}/export`} download><Download size={15} /> Export JSON</a>}
        </div>
        {doc.error && <div className="drawer-alert"><CircleAlert size={17} />{doc.error}</div>}
        {doc.status === 'failed' && <button type="button" className="button secondary" disabled={busy} onClick={retry}><RotateCcw size={16} /> Retry processing</button>}
        {(doc.status === 'queued' || doc.status === 'processing') && <p className="drawer-alert success" role="status"><LoaderCircle className="spin" size={17} />{doc.status === 'queued' ? 'Waiting for the document worker.'
          : progress ? `Reading page ${progress.progress_done} of ${progress.progress_total}.` : 'Reading and validating your document.'}</p>}
        {progress && <progress className="progress" aria-label="Pages processed" max={progress.progress_total} value={progress.progress_done} />}
        {doc.notes.map((note) => <p key={note} className="drawer-alert"><CircleAlert size={17} />{note}</p>)}
        {doc.issues.map((issue) => <p key={issue.code} className="drawer-alert"><CircleAlert size={17} />{issue.message}</p>)}
        {record && <>
          <div className="review-heading"><div><h3>Invoice details</h3><p>{record.source} · {record.method}</p></div>
            {!draft && <button className="button secondary" type="button" onClick={() => { setDraft(structuredClone(record.invoice)); setFeedback(''); setError(''); setWarning(''); }}><Pencil size={15} /> Edit values</button>}
          </div>
          {doc.records.length > 1 && <label className="record-select">Invoice record<select value={record.id} disabled={!!draft}
            onChange={(event) => setRecordId(Number(event.target.value))}>{doc.records.map((item, index) =>
              <option key={item.id} value={item.id}>{index + 1}. {item.invoice.number || 'Unidentified'} · {item.source}</option>)}</select></label>}
          {!!record.issues.length && <div className="validation"><h4><CircleAlert size={16} /> Validation flags</h4>
            <ul>{record.issues.map((issue, index) => <li key={index}>{issue.message}</li>)}</ul></div>}

          {draft ? <form onSubmit={save}>
            <fieldset disabled={busy}>
              <div className="record-grid">{Object.entries(FIELDS).map(([key, label]) =>
                <label key={key} className={flagged.has(key) ? 'flagged' : undefined}>{label}<input value={draft[key] ?? ''} maxLength={200}
                  inputMode={['subtotal', 'tax', 'total'].includes(key) ? 'decimal' : 'text'}
                  placeholder={key === 'date' ? 'YYYY-MM-DD' : undefined} onChange={(event) =>
                    setDraft({ ...draft, [key]: event.target.value })} /></label>)}</div>
              <h4 className="line-title">Line items</h4>
              {draft.line_items.map((item, index) => <div key={index} className="item-edit">
                {Object.entries(ITEMS).map(([key, label]) => <label key={key}>{label}<input value={item[key] ?? ''} maxLength={300}
                  onChange={(event) => updateItem(index, key, event.target.value)} /></label>)}
                <button className="icon-button" type="button" aria-label={`Remove line item ${index + 1}`} onClick={() =>
                  setDraft({ ...draft, line_items: draft.line_items.filter((_, position) => position !== index) })}><X size={16} /></button>
              </div>)}
              <button type="button" className="button secondary" disabled={draft.line_items.length >= 200}
                onClick={() => setDraft({ ...draft, line_items: [...draft.line_items, Object.fromEntries(Object.keys(ITEMS).map((key) => [key, null]))] })}><Plus size={16} /> Add line item</button>
              <div className="review-actions"><button className="button secondary" type="button" onClick={() => { setDraft(null); setError(''); }}>Cancel</button><button className="button primary" type="submit">Save corrections</button></div>
            </fieldset>
          </form> : <>
            <dl className="record-grid">{Object.entries(FIELDS).map(([key, label]) =>
              <div key={key} className={flagged.has(key) ? 'flagged' : undefined}><dt>{label}{flagged.has(key) && <span className="sr-only"> (flagged)</span>}</dt><dd>{record.invoice[key] ?? '—'}</dd></div>)}</dl>
            <h4 className={`line-title ${flagged.has('line_items') ? 'flagged' : ''}`}>Line items</h4>
            {record.invoice.line_items.length ? <div className="table-wrap item-table"><table><thead><tr>{Object.values(ITEMS).map((label) =>
              <th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{record.invoice.line_items.map((item, index) =>
                <tr key={index}>{Object.keys(ITEMS).map((key) => <td key={key}>{item[key] ?? '—'}</td>)}</tr>)}</tbody></table></div> : <p>No verified line items.</p>}
          </>}
          {!!record.matches.length && <div className="matches"><h4><GitCompare size={16} /> Cross-document verification</h4>
            {record.matches.map((match, index) => <div className="match" key={index}><div>
              <strong>{match.kind}</strong><button type="button" className="text-button" onClick={() => {
                if (draft) { setError('Save or cancel your correction before opening another document.'); return; }
                if (match.document_id === id) { setRecordId(match.invoice_id); return; }
                openMatch(match.document_id);
              }}>{match.name} <ArrowUpRight size={14} /></button></div>
              {match.differences.length ? <ul>{match.differences.map(({ field, this: current, other }) =>
                <li key={field}>{COMPARED[field]} <strong>{current ?? '—'}</strong> vs <strong>{other ?? '—'}</strong></li>)}</ul> : <p>Compared fields agree.</p>}
            </div>)}</div>}
        </>}
      </>}
    </div>
  </dialog>;
}
