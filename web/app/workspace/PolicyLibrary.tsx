'use client'

import {useCallback, useEffect, useState, type FormEvent} from 'react'
import './policy.css'

type Document = {
  id: string
  document_key: string
  title: string
  version: number
  effective_from: string
  sha256: string
  publication: 'draft' | 'published' | 'retired'
  ingestion: 'queued' | 'processing' | 'ready' | 'needs_review' | 'failed'
  attempts: number
  page_count: number
  unreadable_pages: number[]
  failure: string | null
  security_review: 'pending' | 'clear' | 'restricted'
  security_pages: number[]
  is_current: boolean
}

type Preview = {
  document: Document
  page: {page_number: number; extracted_text: string; readable: boolean; headings: string[]} | null
}

const API = '/admin/policy-documents'
const PAGE_SIZE = 12
const progress = {
  queued: 'Queued',
  processing: 'Extracting',
  ready: 'Ready to publish',
  needs_review: 'Unreadable pages',
  failed: 'Extraction failed',
}

function status(record: Document) {
  if (record.publication === 'retired') return 'Retired'
  if (record.security_review === 'restricted') return 'Publication blocked'
  if (record.ingestion === 'ready' && record.security_review === 'pending') return 'Checking policy'
  if (record.publication === 'draft') return progress[record.ingestion]
  if (record.is_current) return 'Current'
  return record.effective_from > new Date().toISOString().slice(0, 10) ? 'Scheduled' : 'Superseded'
}

export default function PolicyLibrary({request}: {
  request: (path: string, init?: RequestInit) => Promise<unknown>
}) {
  const [records, setRecords] = useState<Document[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [showUpload, setShowUpload] = useState(false)
  const [selectedId, setSelectedId] = useState('')
  const [uploaded, setUploaded] = useState<Document | null>(null)
  const [pageNumber, setPageNumber] = useState(1)
  const [preview, setPreview] = useState<Preview['page']>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const selected = records.find(item => item.id === selectedId) ?? (uploaded?.id === selectedId ? uploaded : null)

  const load = useCallback(async (start: number, signal?: AbortSignal) => {
    const result = await request(API + '?limit=' + PAGE_SIZE + '&offset=' + start, {signal}) as {items: Document[]; total: number}
    if (signal?.aborted) return
    setRecords(result.items)
    setTotal(result.total)
  }, [request])

  const selectedPending = selected?.ingestion === 'queued' || selected?.ingestion === 'processing'
  const pending = selectedPending || records.some(item => item.ingestion === 'queued' || item.ingestion === 'processing' ||
    (item.ingestion === 'ready' && item.security_review === 'pending'))
  useEffect(() => {
    const control = new AbortController()
    const refresh = async () => {
      try {
        await load(offset, control.signal)
        if (selectedPending && uploaded?.id === selectedId && !control.signal.aborted) {
          const result = await request(API + '/' + selectedId, {signal: control.signal}) as Preview
          if (!control.signal.aborted) setUploaded(result.document)
        }
      } catch (error) {
        if (!control.signal.aborted) {
          setError(error instanceof Error ? error.message : 'The policy library could not load.')
        }
      }
    }
    void refresh()
    const timer = pending ? window.setInterval(refresh, 2000) : undefined
    return () => {
      control.abort()
      window.clearInterval(timer)
    }
  }, [load, offset, pending, request, selectedId, selectedPending, uploaded?.id])

  useEffect(() => {
    const control = new AbortController()
    setPreview(null)
    if (selectedId && (selected?.ingestion === 'ready' || selected?.ingestion === 'needs_review')) {
      request(API + '/' + selectedId + '?page=' + pageNumber, {signal: control.signal})
        .then(result => {
          if (!control.signal.aborted) setPreview((result as Preview).page)
        })
        .catch(error => {
          if (!control.signal.aborted) setError(error.message)
        })
    }
    return () => control.abort()
  }, [request, selectedId, pageNumber, selected?.ingestion])

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const file = form.get('pdf')
    if (!(file instanceof File) || !file.size || file.size > 4 * 1024 * 1024) {
      setError('Choose a PDF of 4 MB or less.')
      return
    }
    const query = new URLSearchParams({
      title: String(form.get('title')),
      document_key: String(form.get('documentKey')),
      effective_from: String(form.get('effectiveFrom')),
    })
    setError('')
    setBusy(true)
    try {
      const result = await request(API + '?' + query, {
        method: 'POST',
        headers: {'Content-Type': 'application/pdf'},
        body: file,
      }) as {document: Document; duplicate: boolean}
      setPageNumber(1)
      setUploaded(result.document)
      setSelectedId(result.document.id)
      setShowUpload(false)
      setNotice(result.duplicate ? 'This version already exists. No duplicate was created.' : 'PDF queued for extraction.')
      setOffset(0)
      await load(0)
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Upload failed.')
    } finally {
      setBusy(false)
    }
  }

  async function change(action: 'publish' | 'retire' | 'reprocess') {
    if (!selected) return
    setError('')
    setBusy(true)
    try {
      const result = await request(API + '/' + selected.id + '/' + action, {method: 'POST'}) as Document
      setUploaded(result)
      setPageNumber(1)
      setNotice(action === 'reprocess' ? 'Extraction queued again.' :
        action === 'retire' ? 'Policy version retired.' : result.is_current ?
          'Policy published and effective.' : 'Policy version published.')
      await load(offset)
    } catch (error) {
      setError(error instanceof Error ? error.message : 'The policy could not be updated.')
    } finally {
      setBusy(false)
    }
  }

  return <section className="policyLibrary" aria-labelledby="policy-library-title">
    <div className="policyLibraryHeader">
      <div>
        <h3 id="policy-library-title">Policy library</h3>
        <p>{total} {total === 1 ? 'version' : 'versions'} · PDF · Up to 4 MB and 80 pages</p>
      </div>
      <button className="secondary" type="button" disabled={busy} aria-expanded={showUpload}
        onClick={() => setShowUpload(!showUpload)}>{showUpload ? 'Cancel upload' : 'Add policy PDF'}</button>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="policyNotice" role="status">{notice}</p>}
    {showUpload && <form className="policyUpload" onSubmit={upload}>
      <label>Policy title<input name="title" maxLength={120} minLength={3} required placeholder="Merchant refund policy" /></label>
      <label>Policy key<input name="documentKey" pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={48} required placeholder="refund-policy" aria-describedby="policy-key-help" /></label>
      <p id="policy-key-help">Reuse the key when uploading another version of the same policy.</p>
      <label>Effective from (UTC)<input type="date" name="effectiveFrom" required defaultValue={new Date().toISOString().slice(0, 10)} /></label>
      <label>PDF file<input type="file" name="pdf" accept=".pdf,application/pdf" required /></label>
      <button className="primary" disabled={busy}>{busy ? 'Uploading…' : 'Queue PDF'}</button>
    </form>}
    {records.length === 0 && <p>No policy PDFs have been uploaded.</p>}
    {records.length > 0 && <ul className="policyVersions">
      {records.map(item => <li key={item.id}>
        <button type="button" className="policyVersion" aria-pressed={item.id === selectedId}
          onClick={() => {setSelectedId(item.id); setPageNumber(1); setError('')}}>
          <span><strong>{item.title}</strong><small>{item.document_key} · v{item.version}</small></span>
          <span className="policyStatus">{status(item)}</span>
        </button>
      </li>)}
    </ul>}
    {total > PAGE_SIZE && <div className="queuePages">
      <button type="button" className="secondary" disabled={offset === 0 || busy}
        onClick={() => {setSelectedId(''); setOffset(offset - PAGE_SIZE)}}>Previous versions</button>
      <span>{Math.floor(offset / PAGE_SIZE) + 1} / {Math.ceil(total / PAGE_SIZE)}</span>
      <button type="button" className="secondary" disabled={offset + PAGE_SIZE >= total || busy}
        onClick={() => {setSelectedId(''); setOffset(offset + PAGE_SIZE)}}>Next versions</button>
    </div>}
    {selected && <section className="policyPreview" aria-label="Policy PDF preview">
      <h4>{selected.title} · Version {selected.version}</h4>
      <p>Effective from {selected.effective_from} UTC · {status(selected)}</p>
      {selected.failure && <p role="status">{selected.failure} Attempt {selected.attempts} of 3.</p>}
      {selected.security_review === 'restricted' && <p role="status">
        This version is excluded from policy search. Upload a corrected PDF.
        {selected.security_pages.length > 0 && ' Review pages ' + selected.security_pages.join(', ') + '.'}
      </p>}
      {selected.unreadable_pages.length > 0 && <p role="status">
        Check pages {selected.unreadable_pages.join(', ')}. Upload a searchable copy to publish.
      </p>}
      {preview && <div className="policyPage">
        <div className="policyPageNav">
          <button type="button" className="secondary" disabled={pageNumber === 1 || busy}
            onClick={() => setPageNumber(pageNumber - 1)}>Previous page</button>
          <span aria-live="polite">Page {preview.page_number} / {selected.page_count}</span>
          <button type="button" className="secondary" disabled={pageNumber >= selected.page_count || busy}
            onClick={() => setPageNumber(pageNumber + 1)}>Next page</button>
        </div>
        {preview.headings.length > 0 && <p className="policyHeadings">{preview.headings.join(' · ')}</p>}
        <pre tabIndex={0} aria-label={'Extracted text from page ' + preview.page_number}>
          {preview.extracted_text || 'No selectable text was found on this page.'}
        </pre>
      </div>}
      <div className="policyActions">
        {selected.publication === 'draft' && selected.ingestion === 'ready' && selected.security_review === 'clear' &&
          <button type="button" className="primary" disabled={busy} onClick={() => change('publish')}>Publish PDF version</button>}
        {selected.publication === 'published' &&
          <button type="button" className="secondary" disabled={busy} onClick={() => change('retire')}>Retire PDF version</button>}
        {selected.publication === 'draft' && ['ready', 'failed', 'needs_review'].includes(selected.ingestion) &&
          <button type="button" className="secondary" disabled={busy} onClick={() => change('reprocess')}>Reprocess PDF</button>}
      </div>
    </section>}
  </section>
}
