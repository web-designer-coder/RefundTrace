'use client'

import {useEffect, useRef, useState} from 'react'
import './connectors.css'

type Filter = 'failed' | 'pending' | 'all'
type Event = {
  connector: string; event_id: string; case_id: string; received_at: string
  processed_at: string | null; result: string | null; retries: number
  failure_code: string | null; replay_count: number; provider_version: string | null
}
type Health = {
  connector: string; pending: number; quarantined: number; conflicts: number
  last_received: string; last_applied: string | null
}
type Listing = {health: Health[]; items: Event[]; has_more: boolean}

const endpoint = '/admin/connector-events'
const pageSize = 12
const failures: Record<string,string> = {
  provider_reference_conflict: 'The provider reference belongs to a different obligation or amount.',
  invalid_snapshot: 'The stored snapshot could not be validated.',
  processing_failed: 'The worker could not apply the event.',
}
const when = (time: string | null) => time ? new Date(time).toLocaleString() : '—'
const eventKey = (item: Event) => item.connector + '/' + item.event_id
const eventPath = (item: Event, action = '') =>
  endpoint + '/' + encodeURIComponent(item.event_id) + action + '?connector=' + encodeURIComponent(item.connector)
const eventStatus = (item: Event) => {
  if (item.result === 'dead') return 'Quarantined'
  if (item.result === 'conflict') return 'Conflicting evidence'
  if (!item.processed_at) return item.retries ? 'Retry scheduled' : 'Queued'
  return item.result === 'stale' ? 'Older or duplicate evidence' : 'Applied'
}

export default function ConnectorOperations({request}: {
  request: (path: string, init?: RequestInit) => Promise<unknown>
}) {
  const [open,setOpen] = useState(false)
  const [filter,setFilter] = useState<Filter>('failed')
  const [page,setPage] = useState(0)
  const [refresh,setRefresh] = useState(0)
  const [listing,setListing] = useState<Listing | null>(null)
  const [selected,setSelected] = useState<Event | null>(null)
  const [busy,setBusy] = useState(false)
  const [notice,setNotice] = useState('')
  const [error,setError] = useState('')
  const replayKey = useRef<{event:string; key:string} | null>(null)

  useEffect(() => {
    if (!open) return
    const abort = new AbortController()
    request(endpoint + '?status=' + filter + '&limit=' + pageSize + '&offset=' + page*pageSize,
      {signal:abort.signal})
      .then(data => {if (!abort.signal.aborted) setListing(data as Listing)})
      .catch(cause => {if (!abort.signal.aborted) setError(cause.message)})
    return () => abort.abort()
  }, [request,open,filter,page,refresh])

  useEffect(() => {
    if (!open || !selected || selected.processed_at) return
    const path = eventPath(selected)
    const abort = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const detail = await request(path,{signal:abort.signal}) as Event
        if (abort.signal.aborted) return
        setSelected(detail)
        if (detail.processed_at) setRefresh(x => x + 1)
      } catch (cause) {
        if (!abort.signal.aborted) setError(cause instanceof Error ? cause.message : 'Event refresh failed.')
      }
    }, 1500)
    return () => {abort.abort(); window.clearTimeout(timer)}
  }, [request,open,selected])

  async function replay() {
    if (!selected || busy || selected.result !== 'dead') return
    setBusy(true); setError(''); setNotice('')
    const event = eventKey(selected)
    if (replayKey.current?.event !== event) replayKey.current = {event,key:crypto.randomUUID()}
    try {
      const result = await request(eventPath(selected,'/replay'), {
        method:'POST', headers:{'Idempotency-Key':replayKey.current.key},
      }) as {replay_number:number;duplicate:boolean}
      replayKey.current = null
      setNotice(result.duplicate ? 'This replay was already queued.' : 'Replay queued using the original event.')
      setSelected(await request(eventPath(selected)) as Event)
      setRefresh(x => x + 1)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The event could not be replayed.')
    } finally {setBusy(false)}
  }

  return <details className="connectorOperations" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Connector health and event replay</summary>
    {open && <>
      <div className="connectorHealth">
        {listing?.health.map(item => <article key={item.connector}>
          <strong>{item.connector}</strong>
          <p>{item.pending} pending · {item.quarantined} quarantined · {item.conflicts} conflicts</p>
          <small>Last received {when(item.last_received)} · Last applied {when(item.last_applied)}</small>
        </article>)}
        {listing?.health.length === 0 && <p>No connector events received.</p>}
      </div>
      <div className="connectorControls">
        <label>Event status <select value={filter} onChange={event => {
          setPage(0); setFilter(event.target.value as Filter); setListing(null); setError('')
        }}>
          <option value="failed">Failed and conflicting</option>
          <option value="pending">Pending</option>
          <option value="all">All events</option>
        </select></label>
        <button type="button" className="secondary" onClick={() => {
          setRefresh(x=>x+1); setSelected(null); setError(''); setNotice('')
        }}>Refresh events</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {listing?.items.length === 0 && <p>No events match this filter.</p>}
      <ul className="connectorEvents">
        {listing?.items.map(item => <li key={eventKey(item)}>
          <button type="button" className="secondary" aria-pressed={selected ? eventKey(selected) === eventKey(item) : false}
            disabled={busy} onClick={() => {setSelected(item); setNotice(''); setError('')}}>
            <strong>{item.event_id}</strong><span>{item.connector} · {eventStatus(item)}</span>
          </button>
        </li>)}
      </ul>
      {(page > 0 || listing?.has_more) && <div className="connectorControls">
        <button type="button" className="secondary" onClick={() => setPage(page-1)} disabled={!page}>Previous events</button>
        <button type="button" className="secondary" onClick={() => setPage(page+1)} disabled={!listing?.has_more}>Next events</button>
      </div>}
      {selected && <section className="connectorDetail" aria-label="Connector event details">
        <h4>{selected.event_id}</h4>
        <p>{eventStatus(selected)} · Case {selected.case_id} · Snapshot {selected.provider_version ?? '—'}</p>
        <p>Received {when(selected.received_at)} · Processed {when(selected.processed_at)}</p>
        <p>{selected.retries} processing failures · {selected.replay_count} replays</p>
        {selected.failure_code && <p>{failures[selected.failure_code] ?? 'The worker could not apply this event.'}</p>}
        {selected.result === 'conflict' && <p>Review the provider evidence and submit a corrected snapshot.</p>}
        {selected.result === 'dead' && <button type="button" className="secondary" disabled={busy}
          onClick={replay}>{busy ? 'Queuing replay…' : 'Replay original event'}</button>}
      </section>}
    </>}
  </details>
}
