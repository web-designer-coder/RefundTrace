'use client'

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import BrandLogo from '../BrandLogo'
import ConnectorOperations from './ConnectorOperations'
import ReviewerInvite from './ReviewerInvite'
import PolicyLibrary from './PolicyLibrary'
import PolicyCitation, {type Citation} from './PolicyCitation'
import './workspace.css'

type User = { actor: string; tenant: string; role: string; csrf: string }
type Summary = {
  id: string; ticket_id: string; order_id: string; amount_minor: number
  remaining_minor: number | null; currency: string; state: string
  reason: string; revision: number; pending: boolean; assignee: string | null
}
type SourceMessage = { speaker: string; body: string; sent_at: string }
type Attempt = {
  provider_ref: string; connector: string; amount_minor: number
  state: string; event_version: number
}
type CaseRecord = Summary & {
  messages: SourceMessage[]; attempts: Attempt[]
  events: { event_id: string; result: string | null; received_at: string }[]
  history: { action: string; recorded_at: string; actor_ref: string }[]
  notes: { actor_id: string; body: string; created_at: string }[]
  draft: string | null; draft_digest: string | null
  draft_policy_version: string | null
  policy_guidance?:string;policy_version: string
  actions: { status: string; remote_id: string | null }[]
}
type Controls = {
  members: {actor_id:string;role:string;active:boolean}[]
  policy: {version:string;guidance:string}
  connectors: {stripe_configured:boolean;zendesk_configured:boolean;pending:number;quarantined:number}
  history: {actor:string;action:string;target:string;recorded_at:string}[]
  security_events: {category:string;recorded_at:string}[]
}
type InvestigationMetrics = {
  runs:number; abstentions:number; fallbacks:number; input_tokens:number; output_tokens:number
  priced_hosted_runs:number; unpriced_hosted_runs:number; estimated_hosted_cost_usd:number|null
  p95_elapsed_ms:number|null; p95_first_evidence_ms:number|null
  breakdown:{route:string;retrieval:string;stop_code:string|null;runs:number}[]
}
type Finding = {
  retrieval_backend:string;plan:string[];revision:number
  run_id: string; prompt_version:string; policy_version:string
  model_revision:string|null
  telemetry?:{route:string;input_tokens:number;output_tokens:number;fallbacks:string[]
    estimated_hosted_cost_usd?:number|null;cost_basis?:string}
  outcome:'ready'|'abstained'; abstention:{code:string;message:string}|null
  trace: InvestigationStep[]
  facts: {currency:string;amount_minor:number;remaining_minor:number|null;verified:boolean;pending:boolean}|null
  case_id: string; intent: string; finding: string; draft: string | null
  human_review_required: boolean; citations: Citation[]
  llm: { enabled: boolean; model: string | null; usage: unknown }
}
type InvestigationStep = {
  step: string; status: 'running'|'done'|'stopped'; selected_by: string; elapsed_ms: number; sources?: number
}
type FeedbackAction = 'accept'|'edit'|'reject'|'escalate'
const stepLabels: Record<string,string> = {
  get_case_evidence: 'Verify case evidence',
  choose_next_tool: 'Choose next evidence check',
  compare_refund_attempts: 'Compare refund attempts',
  search_policy: 'Search applicable policy',
  select_review_draft: 'Select a reply for review',
}
const money = (minor: number | null, currency = 'INR') =>
  minor === null ? 'Unknown' : new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: minor % 100 ? 2 : 0 }).format(minor / 100)

export default function Workspace() {
  const [user, setUser] = useState<User | null>(null)
  const [items, setItems] = useState<Summary[]>([])
  const [active, setActive] = useState<CaseRecord | null>(null)
  const [password, setPassword] = useState('')
  const [username, setUsername] = useState('')
  const [registering, setRegistering] = useState(false)
  const [inviteCode, setInviteCode] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [registered, setRegistered] = useState(false)
  const [note, setNote] = useState('')
  const [draft, setDraft] = useState('')
  const [search, setSearch] = useState('')
  const [stateFilter, setStateFilter] = useState('all')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [live, setLive] = useState(false)
  const [runFinding, setFinding] = useState<Finding | null>(null)
  const [investigationProgress, setInvestigationProgress] = useState('')
  const [feedbackReason, setFeedbackReason] = useState('useful')
  const [feedbackNotice, setFeedbackNotice] = useState('')
  const finding = active && runFinding && runFinding.case_id === active.id &&
    runFinding.revision === active.revision && runFinding.policy_version === active.policy_version
    ? runFinding : null

  const request = useCallback(async (path: string, init: RequestInit = {}) => {
    const headers = new Headers(init.headers)
    if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
    if (user) headers.set('X-Workspace-Session', user.csrf)
    if (user && init.method && init.method !== 'GET') headers.set('X-CSRF-Token', user.csrf)
    const response = await fetch('/api/v1' + path, {
      ...init, headers, credentials: 'same-origin', cache: 'no-store',
    })
    if (!response.ok) {
      if (user && response.status === 401) window.location.reload()
      const body = await response.json().catch(() => ({}))
      const retry = Number(response.headers.get('Retry-After'))
      if (response.status === 429 && retry > 0) throw new Error('Request limit reached. Try again in ' + retry + ' seconds.')
      throw new Error(typeof body.detail === 'string' ? body.detail : 'The request could not be completed.')
    }
    return response.status === 204 ? null : response.json()
  }, [user])

  const [controls,setControls]=useState<Controls|null>(null)
  const [investigationMetrics,setInvestigationMetrics]=useState<InvestigationMetrics|null>(null)
  const [guidance,setGuidance]=useState('')
  async function manage(path?:string,body?:object){
    setBusy(true);setError('')
    try{
      if(path)await request('/admin/'+path,{method:'PUT',body:JSON.stringify(body)})
      const data:Controls=await request('/admin/workspace')
      setControls(data)
      setInvestigationMetrics(await request('/admin/investigation-metrics'))
      if(!path||path==='policy')setGuidance(data.policy.guidance)
      if(path==='policy'&&selection.current)await openCase(selection.current)
    }catch(cause){setError(cause instanceof Error?cause.message:'Workspace controls unavailable.')}
    finally{setBusy(false)}
  }
  const [page,setPage]=useState(0)
  const [metrics,setMetrics]=useState({total:0,needs_review:0,exposure:0,pending_events:0})
  const [conflict,setConflict]=useState(false)
  const edits=useRef(new Map<string,{revision:number,text:string}>())
  const selection=useRef('')
  const queueSeq=useRef(0)
  const detailSeq=useRef(0)
  const revision=useRef(-1)
  const editDraft=(text:string)=>{
    if(!active) return
    edits.current.set(active.id,{revision:edits.current.get(active.id)?.revision ?? active.revision,text})
    setDraft(text)
  }
  const openCase = useCallback(async (id:string,background=false)=>{
    if(background && selection.current!==id) return
    const seq=++detailSeq.current
    if(selection.current!==id){
      revision.current=-1
      setNote('')
      setActive(null)
    }
    selection.current=id
    const record:CaseRecord=await request('/cases/'+id)
    if(seq!==detailSeq.current) return
    if(background && revision.current===record.revision){
      setActive(record)
      if(record.pending)setFinding(null)
      return
    }
    revision.current=record.revision
    const local=edits.current.get(id)
    setConflict(!!local && local.revision!==record.revision)
    setDraft(local?.text ?? record.draft ?? '')
    setActive(record)
    setFinding(null)
  },[request])

  const refreshQueue=useCallback(async ()=>{
    if(!user) return
    const seq=++queueSeq.current
    const query=new URLSearchParams({limit:'25',offset:String(page*25),q:search})
    if(stateFilter!=='all') query.set('state',stateFilter)
    const data=await request('/cases?'+query)
    if(seq!==queueSeq.current) return
    if(page && page*25>=data.total){setPage(0);return}
    setItems(data.items)
    setMetrics({...data,total:data.total??data.items.length})
    if(selection.current && !data.items.some((item:Summary)=>item.id===selection.current) &&
        (stateFilter!=='all'||search.trim()||page>0)) {
      ++detailSeq.current
      selection.current=''
      revision.current=-1
      setActive(null); setFinding(null)
    }
    if(!selection.current && data.items.length) await openCase(data.items[0].id)
  },[user,page,search,stateFilter,request,openCase])

  useEffect(()=>{
    function changeForm() {
      setRegistering(window.location.hash === '#signup')
      setInviteCode(''); setPassword(''); setConfirmation(''); setError(''); setRegistered(false)
    }
    changeForm()
    window.addEventListener('hashchange',changeForm)
    return ()=>window.removeEventListener('hashchange',changeForm)
  },[])

  useEffect(()=>{
    const controller=new AbortController()
    fetch('/api/v1/auth/me',{cache:'no-store',signal:controller.signal})
      .then(r=>r.ok?r.json():null).then(session=>{if(session&&!controller.signal.aborted)setUser(session)})
      .catch(()=>{})
    return ()=>controller.abort()
  },[])

  const sync=useRef(async (_id?:string)=>{})
  useEffect(()=>{
    sync.current=async (id?:string)=>{
      try{
        const current=selection.current
        await Promise.all([refreshQueue(),current&&(!id||current===id)?openCase(current,true):null])
      }catch{setError('Unable to refresh evidence. Check your connection and session.')}
    }
    const timer=setTimeout(()=>{void refreshQueue().catch(()=>setError('Queue unavailable.'))},180)
    return ()=>{clearTimeout(timer);queueSeq.current++}
  },[refreshQueue,openCase])

  useEffect(()=>{
    if(!user) return
    const stream=typeof EventSource==='undefined'?null:new EventSource('/api/v1/stream')
    const timer=setInterval(()=>{if(stream?.readyState!==1)void sync.current()},5000)
    if(stream){
      stream.addEventListener('case_update',event=>{void sync.current(JSON.parse(event.data).case_id)})
      stream.onopen=()=>{setLive(true);void sync.current()}
      stream.onerror=()=>{setLive(false);void sync.current()}
    }
    return ()=>{stream?.close();clearInterval(timer);setLive(false)}
  },[user])

  const filteredItems=items
  function changeQueue(query:string, filter:string, nextPage:number) {
    // Invalidate both pending requests before the debounce. A hidden case must
    // never remain actionable under a new set of search results.
    ++queueSeq.current
    ++detailSeq.current
    selection.current=''
    revision.current=-1
    setActive(null); setItems([]); setFinding(null); setError('')
    setMetrics({total:0,needs_review:0,exposure:0,pending_events:0})
    setPage(nextPage); setSearch(query); setStateFilter(filter)
  }
  const {needs_review:needsReview,exposure,pending_events:pendingEvents,total}=metrics

  async function signIn(event: FormEvent) {
    event.preventDefault()
    setBusy(true); setError(''); setRegistered(false)
    try {
      if (registering) {
        if (password !== confirmation) throw new Error('Passwords do not match.')
        if (password.trim().length < 15) throw new Error('Use at least 15 characters for your password.')
        const account = await request('/auth/signup', {
          method:'POST', body:JSON.stringify({username:username.trim(), password, code:inviteCode.trim()}),
        })
        window.history.replaceState(null,'',window.location.pathname)
        setUsername(account.username); setPassword(''); setConfirmation(''); setInviteCode('')
        setRegistering(false); setRegistered(true)
        return
      }
      const session = await request('/auth/login', {
        method: 'POST', body: JSON.stringify({ username:username.trim(), password }),
      })
      setUser(session); setPassword('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Sign-in failed.')
    } finally { setBusy(false) }
  }

  async function signOut() {
    setBusy(true)
    try {
      await request('/auth/logout', { method: 'POST' })
      window.location.replace(window.location.pathname)
    } catch {
      setError('Sign-out could not be confirmed. Check your connection and try again.')
      setBusy(false)
    }
  }

  async function runInvestigation() {
    if (!active || !user || selection.current !== active.id) return
    setBusy(true); setError('')
    setFinding(null); setFeedbackNotice(''); setFeedbackReason('useful')
    setInvestigationProgress('Starting investigation…')
    try {
      const response = await fetch('/api/v1/cases/' + active.id + '/investigate', {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: {Accept:'text/event-stream', 'X-CSRF-Token':user.csrf, 'X-Workspace-Session':user.csrf},
      })
      if (!response.ok) {
        if (response.status === 401) window.location.reload()
        const body = await response.json().catch(() => ({}))
        const retry = Number(response.headers.get('Retry-After'))
        if (response.status === 429 && retry > 0) throw new Error('Request limit reached. Try again in ' + retry + ' seconds.')
        throw new Error(typeof body.detail === 'string' ? body.detail : 'Investigation failed.')
      }
      if (!response.body) throw new Error('Investigation progress is unavailable.')
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
      let pending = ''
      let complete = false
      try {
        while (!complete) {
          const {value, done} = await reader.read()
          if (done) break
          pending += value
          const frames = pending.split('\n\n')
          pending = frames.pop() ?? ''
          for (const frame of frames) {
            const [event, data] = frame.split('\n')
            if (!data?.startsWith('data: ')) continue
            const payload = JSON.parse(data.slice(6))
            if (event === 'event: progress' && payload.status === 'running') {
              setInvestigationProgress(stepLabels[payload.step] || 'Checking evidence')
            }
            if (event === 'event: error') throw new Error(payload.detail || 'Investigation interrupted.')
            if (event === 'event: result') {
              const result: Finding = payload
              if (result.case_id !== active.id || result.revision !== revision.current || selection.current !== active.id) {
                throw new Error('Case changed. Rerun the investigation.')
              }
              if (result.policy_version !== active.policy_version) {
                await openCase(active.id, true)
                if (result.revision !== revision.current || selection.current !== active.id) {
                  throw new Error('Case changed. Rerun the investigation.')
                }
              }
              setFinding(result)
              complete = true
            }
          }
        }
      } finally {
        await reader.cancel().catch(() => {})
      }
      if (!complete) throw new Error('The investigation ended before returning a result.')
    }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Investigation failed.') }
    finally { setBusy(false); setInvestigationProgress('') }
  }

  async function recordFeedback(action: FeedbackAction) {
    if (!active || !finding) return
    setFeedbackNotice('')
    try {
      await request('/cases/' + active.id + '/investigations/' + finding.run_id + '/feedback', {
        method: 'POST', body: JSON.stringify({action, reason: feedbackReason}),
      })
      setFeedbackNotice('Investigation feedback recorded.')
    } catch (error) {
      setFeedbackNotice(error instanceof Error ? error.message : 'Feedback could not be saved.')
    }
  }

  async function saveDraft() {
    if (!active || !draft.trim()) return
    setBusy(true); setError('')
    try {
      const updated = await request('/cases/' + active.id + '/draft', {
        method: 'PATCH', body: JSON.stringify({revision: active.revision, draft, policy_version: active.policy_version}),
      })
      edits.current.delete(active.id);setConflict(false);revision.current=updated.revision;setActive(updated); setDraft(updated.draft || ''); await refreshQueue()
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Draft could not be saved.') }
    finally { setBusy(false) }
  }

  async function addNote(event: FormEvent) {
    event.preventDefault()
    if (!active || !note.trim()) return
    setBusy(true); setError('')
    try {
      const updated = await request('/cases/' + active.id + '/notes', {
        method: 'POST', body: JSON.stringify({ revision: active.revision, body: note }),
      })
      setActive(updated); setNote(''); await refreshQueue()
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Note could not be added.') }
    finally { setBusy(false) }
  }

  async function act(action: string) {
    if (!active) return
    setBusy(true); setError('')
    try {
      await request('/cases/' + active.id + '/actions/' + action, {
        method: 'POST', body: JSON.stringify({ revision: active.revision }),
      })
      await openCase(active.id); await refreshQueue()
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Case action failed.') }
    finally { setBusy(false) }
  }

  async function approve() {
    if (!active?.draft_digest) return
    setBusy(true); setError('')
    try {
      await request('/cases/' + active.id + '/approve', {
        method: 'POST',
        headers: { 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({
          revision: active.revision, draft_digest: active.draft_digest,
          policy_version: active.policy_version, target: active.ticket_id,
        }),
      })
      await openCase(active.id); await refreshQueue()
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Approval could not be queued.') }
    finally { setBusy(false) }
  }

  async function dispatch() {
    if (!active) return
    setBusy(true); setError('')
    try {
      const result = await request('/simulator/helpdesk/dispatch?case_id=' + active.id, { method: 'POST' })
      if(result.status==='deferred')setError('New evidence is pending. Delivery deferred.')
      if(result.status==='cancelled')setError('Approval expired. Review the latest evidence and policy.')
      if (result.status === 'empty') setError('No follow-up was acquired for this case. If the approval is still queued, try again.')
      if (active) await openCase(active.id)
      await refreshQueue()
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Follow-up dispatch failed.') }
    finally { setBusy(false) }
  }

  if (!user) return <main className="loginShell">
    <div className="loginBrand">
      <a href="/" className="loginBrandHome" aria-label="Tracedot home"><BrandLogo/></a>
      <span>OPERATIONS / WORKSPACE</span>
    </div>
    <form className="loginCard" onSubmit={signIn}>
      <div className="kicker">PRIVATE WORKSPACE · LOCAL DEMO</div>
      <h1>{registering?'Create a reviewer account':'Sign in to review cases'}</h1>
      <p>{registering?'Enter the username and one-time code from your workspace administrator.':'Use a local reviewer, approver, or administrator account.'}</p>
      {registered && <p role="status">Account created. Sign in with your new password.</p>}
      <label>Username<input value={username} onChange={event => setUsername(event.target.value)}
        maxLength={registering?32:64} minLength={registering?3:1} pattern={registering?'[A-Za-z0-9_\\-]{3,32}':undefined}
        title="Use letters, numbers, underscores or hyphens" autoCapitalize="none" autoComplete="username" required /></label>
      {registering && <label>Invitation code<input value={inviteCode} onChange={e=>setInviteCode(e.target.value.trim())}
        minLength={32} maxLength={32} autoComplete="one-time-code" autoCapitalize="none" spellCheck={false} required /></label>}
      <label>Password<input type="password" value={password} onChange={event => setPassword(event.target.value)}
        minLength={registering?15:1} maxLength={256} autoComplete={registering?'new-password':'current-password'} required /></label>
      {registering && <><small>Use at least 15 characters.</small>
        <label>Confirm password<input type="password" value={confirmation} onChange={e=>setConfirmation(e.target.value)} autoComplete="new-password" required /></label></>}
      {error && <div className="error" role="alert">{error}</div>}
      <button disabled={busy}>{registering?(busy?'Creating account…':'Create account'):(busy?'Signing in…':'Continue securely')}</button>
      <div className="authSwitch">{registering?'Already registered? ':'Have an invitation? '}
        <a href={registering?'#signin':'#signup'} onClick={e=>{if(busy)e.preventDefault()}}>{registering?'Sign in':'Sign up'}</a>
      </div>
      {!registering && <small>{process.env.NEXT_PUBLIC_ISOLATED_DEMO === 'true' ? 'Use the demo credentials supplied by your workspace administrator.' : 'Local credentials are in RefundTrace/data/local/accounts.txt'}</small>}
    </form>
  </main>

  return <main className="workShell">
    <header className="workTop">
      <a href="/" className="workBrand" aria-label="Tracedot home"><BrandLogo/></a>
      <div className="session"><span className="liveDot" />Local workspace · {user.tenant}</div>
      <div className="userBox"><b>{user.actor}</b><span>{user.role}</span><button className="quiet" onClick={signOut} disabled={busy}>Sign out</button></div>
    </header>
    <div className="workGrid">
      <aside className="queue" aria-label="Investigation queue">
        <div className="queueTitle"><div><div className="kicker">REVIEW QUEUE</div><h1>Investigations</h1></div><span className="count">{total}</span></div>
        <div className="queueMeta">Synthetic support cases <span role="status">{live ? <><i className="liveDot" /> Live</> : 'Polling every 5s'}</span></div>
        <label className="queueSearch">Find a case<input disabled={busy} maxLength={64} value={search} onChange={event => changeQueue(event.target.value,stateFilter,0)} placeholder="Ticket, order, or reason" /></label>
        <label className="queueFilter">Show<select disabled={busy} value={stateFilter} onChange={event => changeQueue(search,event.target.value,0)}><option value="all">All states</option><option value="approved">Approved</option><option value="review">Needs review</option><option value="hold">On hold</option><option value="escalated">Escalated</option><option value="superseded">Resolved</option><option value="linked">Linked follow-up</option></select></label>
        <div className="queueList">{filteredItems.map(record =>
          <button className={'queueItem ' + (active?.id === record.id ? 'selected' : '')} key={record.id} disabled={busy} onClick={() => openCase(record.id).catch(()=>setError("Case unavailable."))} aria-current={active?.id === record.id ? 'true' : undefined}>
            <div className="caseLine"><strong>#{record.ticket_id}</strong><span className={'pill ' + record.state}>{record.state}</span></div>
            <div className="caseMoney">{money(record.remaining_minor, record.currency)} <small>open</small></div>
            <div className="caseReason">{record.reason}</div>
            <small>{record.order_id} · rev {record.revision}{record.pending ? ' · event pending' : ''}</small>
          </button>
        )}</div>
        {total>25 && <nav aria-label="Queue pages" className="queuePages">
          <button className="secondary" disabled={busy||!page} onClick={()=>changeQueue(search,stateFilter,page-1)}>Previous</button>
          <span aria-live="polite">{page+1} / {Math.ceil(total/25)}</span>
          <button className="secondary" disabled={busy||(page+1)*25>=total} onClick={()=>changeQueue(search,stateFilter,page+1)}>Next</button>
        </nav>}
        {filteredItems.length === 0 && <p className="queueEmpty">No cases match these filters.</p>}
      </aside>

      <section className="casePane" aria-label="Case investigation workspace">
        <div className="workspaceMetrics" aria-label="Queue analytics">
          <article><small>OPEN INVESTIGATIONS</small><b>{needsReview}</b><span>Across {total} {total===1?'case':'cases'}</span></article>
          <article><small>UNRESOLVED AMOUNT</small><b>{money(exposure)}</b><span>Verified local queue exposure</span></article>
          <article><small>EVENTS PROCESSING</small><b>{pendingEvents}</b><span>{pendingEvents ? 'Awaiting reconciliation' : 'All received events processed'}</span></article>
        </div>
        {error && <div className="error" role="alert">{error}</div>}
        {user.role==='admin' && <section className="panel adminPanel">
          <div className="panelTitle"><h3>Workspace controls</h3><button className="secondary" disabled={busy} onClick={()=>controls?setControls(null):manage()}>{controls?'Close':'Manage workspace'}</button></div>
          {controls && <>
            <p>Stripe {controls.connectors.stripe_configured?'configured':'offline'} · Zendesk {controls.connectors.zendesk_configured?'configured':'simulator'} · {controls.connectors.pending} pending · {controls.connectors.quarantined} quarantined</p>
            <ConnectorOperations request={request} />
            <ReviewerInvite request={request}/>
            {controls.members.map(m=><div className="memberRow" key={m.actor_id}>
              <b>{m.actor_id}</b><select aria-label={'Role for '+m.actor_id} value={m.role} disabled={m.actor_id===user.actor||busy} onChange={e=>manage('members/'+m.actor_id,{role:e.target.value,active:m.active})}>
              {['reviewer','approver','admin'].map(r=><option key={r}>{r}</option>)}</select>
              <button className="secondary" disabled={busy||m.actor_id===user.actor} onClick={()=>manage('members/'+m.actor_id,{role:m.role,active:!m.active})}>{m.active?'Suspend':'Reactivate'}</button></div>)}
            <label>Reviewer guidance<textarea maxLength={1500} value={guidance} onChange={e=>setGuidance(e.target.value)}/></label>
            <button className="primary" disabled={busy||guidance.trim().length<3||controls.policy.guidance===guidance} onClick={()=>manage('policy',{guidance,version:controls.policy.version})}>Publish guidance</button>
            <p>Publishing invalidates outstanding approvals under the previous policy.</p>
            <details><summary>Administration history</summary>{controls.history.map((h,i)=><p key={i}>{h.actor} · {h.action} · {h.target} · {new Date(h.recorded_at).toLocaleString()}</p>)}</details>
            {investigationMetrics && <details><summary>Investigation metrics · 24 hours</summary>
              {investigationMetrics.runs === 0 ? <p>No measured runs yet.</p> : <>
                <p>{investigationMetrics.runs} runs · {investigationMetrics.abstentions} abstentions · {investigationMetrics.fallbacks} fallbacks</p>
                <p>p95 result {investigationMetrics.p95_elapsed_ms ?? '—'} ms · p95 first evidence {investigationMetrics.p95_first_evidence_ms ?? '—'} ms</p>
                <p>{investigationMetrics.input_tokens} input tokens · {investigationMetrics.output_tokens} output tokens</p>
                {investigationMetrics.priced_hosted_runs > 0 && <p>
                  Estimated hosted cost ${investigationMetrics.estimated_hosted_cost_usd?.toFixed(6)} · {investigationMetrics.priced_hosted_runs} priced runs
                </p>}
                {investigationMetrics.unpriced_hosted_runs > 0 && <p>{investigationMetrics.unpriced_hosted_runs} hosted runs without a complete estimate</p>}
                {investigationMetrics.breakdown.map(row => <p key={[row.route,row.retrieval,row.stop_code].join('/')}>
                  {row.route} · {row.retrieval} · {row.stop_code?.replaceAll('_',' ') || 'ready'} · {row.runs}
                </p>)}
              </>}
            </details>}
            <details><summary>Security events</summary>
              {!controls.security_events?.length && <p>No security events recorded.</p>}
              {controls.security_events?.map((item, index) => <p key={index}>
                {item.category.replaceAll('_', ' ')} · {new Date(item.recorded_at).toLocaleString()}
              </p>)}
            </details>
            <PolicyLibrary request={request}/>
          </>}
        </section>}
        {!active ? <div className="emptyState">Choose a case from the queue to inspect its evidence.</div> : <>
          <div className="caseHead">
            <div><div className="kicker">CASE / {active.id} / REV {active.revision}</div><h2>Refund review <span className={'pill ' + active.state}>{active.state}</span></h2><p>{active.reason}</p></div>
            <div className="caseButtons">
              <button className="secondary" onClick={() => openCase(active.id).catch(()=>setError('Unable to refresh evidence. Try again.'))} disabled={busy}>Refresh evidence</button>
              {user.role!=='admin' && <>
              {user.role==='approver'&&active.state==='escalated'&&<button className="secondary" onClick={()=>act('reopen')} disabled={busy}>Reopen</button>}
              <button className="secondary" onClick={() => act(active.assignee ? 'release' : 'claim')} disabled={busy || !['review','hold','escalated'].includes(active.state) || (!!active.assignee && active.assignee !== user.actor)}>{active.assignee === user.actor ? 'Release case' : active.assignee ? 'Assigned to ' + active.assignee : 'Claim case'}</button>
              <button className="secondary" onClick={() => act('escalate')} disabled={busy || !['review', 'hold'].includes(active.state)}>Escalate</button></>}
            </div>
          </div>
          <div className="facts">
            <article><small>ORIGINAL OBLIGATION</small><b>{money(active.amount_minor, active.currency)}</b><span>{active.order_id}</span></article>
            <article><small>UNRESOLVED</small><b>{money(active.remaining_minor, active.currency)}</b><span>Calculated from provider evidence</span></article>
            <article><small>PAYMENT EVIDENCE</small><b>{active.attempts.length} {active.attempts.length===1?'attempt':'attempts'}</b><span>Events applied · {active.events.filter(item => item.result === 'applied').length}</span></article>
          </div>
          <div className="detailGrid">
            <section className="panel">
              <div className="panelTitle"><div><div className="kicker">SOURCE RECORD</div><h3>Closed conversation</h3></div><span className="pill neutral">Ticket #{active.ticket_id}</span></div>
              {active.messages.map((item, index) => <blockquote key={index}><small>{item.speaker} · {new Date(item.sent_at).toLocaleString()}</small><p>“{item.body}”</p></blockquote>)}
              <div className="panelTitle subTitle"><div><div className="kicker">PROVIDER LEDGER</div><h3>Refund attempts</h3></div></div>
              <div className="ledger">{active.attempts.map(item => <div key={item.provider_ref}><span><b>{item.provider_ref}</b><small>{item.connector} · v{item.event_version}</small></span><span>{money(item.amount_minor, active.currency)}</span><span className={'pill ' + item.state}>{item.state}</span></div>)}</div>
              <div className="panelTitle subTitle"><div><div className="kicker">AUDIT TRAIL</div><h3>Recent activity</h3></div></div>
              <ol className="audit">{active.history.slice(-8).reverse().map((item, index) => <li key={index}><b>{item.action.replaceAll('_', ' ')}</b><span>{item.actor_ref} · {new Date(item.recorded_at).toLocaleString()}</span></li>)}</ol>
              <div className="panelTitle subTitle"><div><div className="kicker">TEAM NOTES</div><h3>Reviewer context</h3></div></div>
              <ol className="audit">{active.notes.map((item, index) => <li key={index}><b>{item.body}</b><span>{item.actor_id} · {new Date(item.created_at).toLocaleString()}</span></li>)}</ol>
              {user.role!=="admin" && !['approved','dispatching','linked','unknown'].includes(active.state) && <form className="noteForm" onSubmit={addNote}><label htmlFor="review-note">Add an internal note</label><div><input id="review-note" value={note} onChange={event => setNote(event.target.value)} maxLength={1000} placeholder="Record a useful handoff detail" /><button className="secondary" disabled={busy || !note.trim()}>Add note</button></div></form>}
            </section>

            <section className="panel assistPanel">
              <div className="panelTitle"><div><div className="kicker">ASSISTED REVIEW</div><h3>Policy-grounded finding</h3></div><span className="aiMark">AI</span></div>
              <p className="helpText">The assistant reads this case and its policy sources. Every suggestion needs human review.</p>
              <button className="primary" onClick={runInvestigation} disabled={busy}>{busy ? 'Checking evidence…' : 'Run investigation'}</button>
              {investigationProgress && <p className="helpText" role="status">{investigationProgress}</p>}
              {finding && <div className="aiResult">
                <div className="intentRow"><span>Intent hint</span><b>{finding.intent.replaceAll('_', ' ')}</b></div>
                <div className="confidence">{finding.llm.enabled ? 'Selected with ' + finding.llm.model : 'Extractive local guidance'} · Human review required</div>
                <h4>Investigation finding</h4><p>{finding.finding}</p>
                {finding.outcome === 'abstained' && <p className="investigationStatus">Review needed · No draft suggested</p>}
                {finding.facts && <dl className="investigationFacts">
                  <div><dt>Obligation</dt><dd>{money(finding.facts.amount_minor, finding.facts.currency)}</dd></div>
                  <div><dt>Outstanding</dt><dd>{money(finding.facts.remaining_minor, finding.facts.currency)}</dd></div>
                  <div><dt>Provider evidence</dt><dd>{finding.facts.pending ? 'Update pending' : finding.facts.verified ? 'Verified record' : 'Unverified record'}</dd></div>
                </dl>}
                {finding.draft && user.role!=="admin" && <><h4>Suggested draft</h4><p>{finding.draft}</p><button className="secondary" onClick={() => editDraft(finding.draft || '')}>Load draft for editing</button></>}
                <h4>Evidence and policy citations</h4>
                <p className="helpText">{finding.retrieval_backend} · {finding.plan?.map(x=>x.replaceAll('_',' ')).join(' → ')}</p>
                {finding.citations.map(source => source.type === 'policy_pdf'
                  ? <PolicyCitation source={source} request={request} key={source.id}/>
                  : <article className="citation" key={source.id}><b>{source.id} · {source.title || source.type}</b><p>{source.text}</p>{source.score !== undefined && <small>Relevance {source.score}</small>}</article>)}
                <details className="investigationTrace">
                  <summary>Investigation trace</summary>
                  <p>Prompt {finding.prompt_version} · Policy {finding.policy_version}</p>
                  {finding.telemetry && <p>{finding.telemetry.route} · {finding.telemetry.input_tokens} input tokens · {finding.telemetry.output_tokens} output tokens</p>}
                  {finding.telemetry?.estimated_hosted_cost_usd != null &&
                    <p>Estimated hosted cost ${finding.telemetry.estimated_hosted_cost_usd.toFixed(6)}</p>}
                  {finding.telemetry?.cost_basis === 'hosted_unpriced' && <p>Hosted cost estimate unavailable</p>}
                  {finding.model_revision && <p>Model revision {finding.model_revision.slice(0,12)}</p>}
                  <ol>{finding.trace.filter(step=>step.status!=='running').map((step,index) =>
                    <li key={index}>
                      <span>{stepLabels[step.step] || step.step} · {step.status}</span>
                      <small>{step.selected_by} · {step.elapsed_ms} ms{step.sources !== undefined ? ' · ' + step.sources + ' sources' : ''}</small>
                    </li>)}</ol>
                </details>
                {user.role !== 'admin' && <div className="investigationFeedback">
                  <label>Feedback reason<select value={feedbackReason} onChange={event=>setFeedbackReason(event.target.value)}>
                    <option value="useful">Useful finding</option>
                    <option value="wording">Draft wording</option>
                    <option value="missing_evidence">Missing evidence</option>
                    <option value="incorrect">Incorrect finding</option>
                    <option value="needs_review">Needs more review</option>
                  </select></label>
                  <div aria-label="Record investigation feedback" role="group">
                    {(['accept','edit','reject','escalate'] as FeedbackAction[]).map(action =>
                      <button className="secondary" key={action} type="button"
                        onClick={()=>recordFeedback(action)}>{action[0].toUpperCase()+action.slice(1)} feedback</button>)}
                  </div>
                  {feedbackNotice && <p role="status">{feedbackNotice}</p>}
                </div>}
              </div>}
            </section>
          </div>

          <section className="panel draftPanel">
            <div className="panelTitle"><div><div className="kicker">HUMAN REVIEW</div><h3>Internal response draft</h3></div><span className="kicker">Policy {active.policy_version}</span></div>
            {active.policy_guidance && <p className="helpText">{active.policy_guidance}</p>}
            {conflict && <div role="alert">Evidence changed. Your unsaved text is preserved. Review the latest evidence before continuing.
            <button className="secondary" onClick={()=>{edits.current.set(active.id,{revision:active.revision,text:draft});setConflict(false)}}>Keep my text</button>
            <button className="secondary" onClick={()=>{edits.current.delete(active.id);setDraft(active.draft||'');setConflict(false)}}>Use saved text</button></div>}
            <textarea aria-label="Internal response draft" maxLength={4000} disabled={busy||user.role==="admin"||active.state!=='review'} value={draft} onChange={event => editDraft(event.target.value)} placeholder="Write a factual draft for human review…" />
            <div className="draftActions"><span>Approval requires a saved draft and current evidence revision.</span><div>
              {user.role!=="admin" && <button className="secondary" onClick={saveDraft} disabled={busy || conflict || active.pending || active.state!=="review" || !draft.trim()}>Save draft</button>}
              {active.draft && user.role !== 'admin' && <button className="secondary" onClick={() => act('reject')} disabled={busy || !['review','hold','escalated'].includes(active.state)}>Reject draft</button>}
              {user.role === 'approver' && <button className="primary" onClick={approve} disabled={busy || conflict || active.pending || active.state!=="review" || !active.draft_digest || active.draft_policy_version !== active.policy_version || draft !== (active.draft || '')}>Queue approval</button>}
              {user.role === 'admin' && <button className="secondary" onClick={dispatch} disabled={busy || active.state!=='approved' || active.pending}>Dispatch approved follow-up</button>}
            </div></div>
            {active.actions.at(-1)?.status === 'cancelled' &&
              <p className="helpText" role="status">The last approval was cancelled. Review the current evidence and policy before preparing another follow-up.</p>}
            {active.draft && active.draft_policy_version !== active.policy_version && <p className="helpText">
              Review and save this draft against the current policy before approving it.
            </p>}
          </section>
        </>}
      </section>
    </div>
  </main>
}
