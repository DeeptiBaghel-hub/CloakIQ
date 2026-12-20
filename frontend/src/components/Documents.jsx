import { useEffect, useRef, useState } from 'react';
import { deleteDocument, extractDocument, getDocuments, uploadDocument } from '../api.js';
import { DEPARTMENTS, ROLE_DEPARTMENTS, ROLE_LABEL } from '../constants.js';
import { ACCEPT, fileKind, fileProblem, titleFromName } from '../files.js';

export default function Documents() {
  const [documents, setDocuments] = useState(null);
  const [title, setTitle] = useState('');
  const [department, setDepartment] = useState('general');
  const [content, setContent] = useState('');
  const [roles, setRoles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [extracted, setExtracted] = useState(null); // {kind, pages, words} for a PDF / Word file
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const formRef = useRef(null);

  const refresh = async () => {
    const result = await getDocuments();
    setDocuments(result.documents);
  };

  useEffect(() => {
    refresh().catch((err) => setError(err.message));
  }, []);

  const chooseFile = async (event) => {
    const input = event.target;
    const file = input.files?.[0];
    if (!file) return;
    setError('');
    setNotice('');
    setExtracted(null);
    const problem = fileProblem(file);
    if (problem) {
      setError(problem);
      input.value = '';
      return;
    }
    try {
      if (fileKind(file.name) === 'text') {
        setContent(await file.text());
        setTitle(titleFromName(file.name));
      } else {
        setReading(true);
        const result = await extractDocument(file);
        setContent(result.content);
        setTitle(result.title);
        setExtracted({ kind: result.kind, pages: result.pages, words: result.words });
      }
    } catch (err) {
      setContent('');
      setError(err.message || 'Could not read that file.');
      input.value = '';
    } finally {
      setReading(false);
    }
  };

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const document = await uploadDocument({ title, department, content, roles });
      setDocuments((current) => [...(current ?? []), document]);
      setTitle('');
      setContent('');
      setRoles([]);
      setExtracted(null);
      formRef.current?.reset();
      setNotice(roles.length > 0
        ? `Document added. Only ${roles.map((r) => ROLE_LABEL[r]).join(' and ')} (and admins) can read it.`
        : 'Document added. Access is limited to employees cleared for its department.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (document) => {
    if (!window.confirm(`Remove "${document.title}" from search?`)) return;
    setError('');
    setNotice('');
    try {
      await deleteDocument(document.id);
      setDocuments((current) => current.filter((entry) => entry.id !== document.id));
      setNotice(`"${document.title}" was removed from search.`);
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="page documents">
      <h1 className="page-title">Company documents</h1>
      <p className="muted lede">
        Upload a PDF, Word (.docx), Markdown or text file, then choose who can read it. The company is taken from your signed-in
        account; employees only retrieve documents allowed by their role.
      </p>

      <form ref={formRef} className="document-form" onSubmit={submit}>
        <h2>Upload a document</h2>
        <p className="muted">PDF and Word up to 10 MB, text up to 1 MB. Scanned (image-only) PDFs are not supported. Do not upload confidential or regulated data to this demo.</p>
        <div className="field">
          <label htmlFor="document-file">File (PDF, Word, Markdown or text)</label>
          <input id="document-file" type="file" accept={ACCEPT} onChange={chooseFile} disabled={reading} />
          {reading && <p className="muted" role="status">Reading the file…</p>}
          {extracted && !reading && (
            <details className="preview">
              <summary>
                Read {extracted.words.toLocaleString()} words{extracted.pages ? ` from ${extracted.pages} page${extracted.pages === 1 ? '' : 's'}` : ''}. Check the text looks right.
              </summary>
              <pre>{content.slice(0, 1500)}{content.length > 1500 ? '\n…' : ''}</pre>
            </details>
          )}
        </div>
        <div className="field">
          <label htmlFor="document-title">Document title</label>
          <input id="document-title" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={120} required />
        </div>
        <div className="field">
          <label htmlFor="document-department">Who can read it?</label>
          <select id="document-department" value={department} onChange={(event) => { setDepartment(event.target.value); setRoles([]); }}>
            {DEPARTMENTS.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
          </select>
        </div>
        <fieldset className="field role-limit">
          <legend>Narrow it further (optional)</legend>
          <p className="muted">Leave empty for everyone cleared for the department. Admins can always read it.</p>
          {Object.keys(ROLE_DEPARTMENTS).filter((r) => r !== 'admin' && ROLE_DEPARTMENTS[r].includes(department)).map((r) => (
            <label key={r} className="check">
              <input
                type="checkbox"
                checked={roles.includes(r)}
                onChange={(event) => setRoles((cur) => (event.target.checked ? [...cur, r] : cur.filter((x) => x !== r)))}
              />
              {ROLE_LABEL[r]} only
            </label>
          ))}
        </fieldset>
        <button className="btn" disabled={busy || reading || !title.trim() || !content.trim()}>
          {busy ? 'Uploading…' : 'Add to company knowledge'}
        </button>
      </form>

      {error && <p className="notice" role="alert">{error}</p>}
      {notice && <p className="success-notice" role="status">{notice}</p>}

      <section className="document-list" aria-labelledby="uploaded-heading">
        <h2 id="uploaded-heading">Uploaded documents</h2>
        {documents === null ? <p className="muted">Loading…</p> : documents.length === 0 ? (
          <p className="muted">No company documents uploaded yet.</p>
        ) : (
          <ul>
            {documents.map((document) => (
              <li key={document.id}>
                <span><strong>{document.title}</strong><span className="sub">
                  {DEPARTMENTS.find((item) => item.key === document.department)?.label ?? document.department}
                  {document.roles?.length > 0 && ` · only ${document.roles.map((r) => ROLE_LABEL[r] ?? r).join(', ')}`}
                </span></span>
                <button className="textlink" onClick={() => revoke(document)}>Remove access</button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
