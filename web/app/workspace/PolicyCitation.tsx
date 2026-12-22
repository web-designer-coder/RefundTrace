'use client'

import {useState} from 'react'
import './policy.css'

export type Citation = {
  id: string
  title?: string
  type?: string
  text: string
  score?: number
  document_id?: string
  version?: number
  page_number?: number
  heading?: string | null
  effective_from?: string
}

type CitedPage = {title: string; version: number; page_number: number; extracted_text: string}

export default function PolicyCitation({source, request}: {
  source: Citation
  request: (url: string, init?: RequestInit) => Promise<unknown>
}) {
  const [page, setPage] = useState<CitedPage | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function open() {
    setError('')
    setBusy(true)
    try {
      setPage(await request('/policy-sources/' + source.document_id + '/pages/' +
        source.page_number) as CitedPage)
    } catch (error) {
      setError(error instanceof Error ? error.message : 'The cited page could not load.')
    } finally {
      setBusy(false)
    }
  }

  return <article className="citation policyCitation">
    <strong>{source.title}</strong>
    <p className="policyCitationMeta">Version {source.version} · Page {source.page_number} · Effective {source.effective_from}</p>
    {source.heading && <small>{source.heading}</small>}
    <p>{source.text}</p>
    <button className="secondary" type="button" disabled={busy} aria-expanded={Boolean(page)}
      onClick={() => page ? setPage(null) : open()}>
      {page ? 'Close page' : busy ? 'Loading policy page…' : 'View policy page ' + source.page_number}
    </button>
    {error && <p className="error" role="alert">{error}</p>}
    {page && <section className="policyPage" aria-label={'Policy page ' + page.page_number}>
      <p>{page.title} · Version {page.version} · Page {page.page_number}</p>
      <pre tabIndex={0} aria-label={'Extracted policy text, page ' + page.page_number}>{page.extracted_text}</pre>
    </section>}
  </article>
}
