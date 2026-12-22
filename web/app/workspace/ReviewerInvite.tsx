'use client'

import {useState, type FormEvent} from 'react'

type Invitation = {username:string; code:string; expires_at:string}

export default function ReviewerInvite({request}: {
  request:(path:string, init?:RequestInit)=>Promise<Invitation>
}) {
  const [name,setName] = useState('')
  const [invite,setInvite] = useState<Invitation|null>(null)
  const [busy,setBusy] = useState(false)
  const [notice,setNotice] = useState('')

  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const revoke = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'revoke'
    setBusy(true)
    setNotice('')
    setInvite(null)
    try {
      if (revoke) {
        await request('/admin/invitations/'+encodeURIComponent(name),{method:'DELETE'})
        setNotice('Invitation revoked.')
      } else {
        const created = await request('/admin/invitations',{
          method:'POST', body:JSON.stringify({username:name}),
        })
        setInvite(created)
      }
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Invitation could not be updated.')
    } finally { setBusy(false) }
  }

  return <details onToggle={event=>{if(!event.currentTarget.open)setInvite(null)}}>
    <summary>Invite a reviewer</summary>
    <form className="reviewerInvite" onSubmit={submit}>
      <p>New reviewers can read this workspace’s cases and prepare drafts. Creating another code replaces the previous one for this username.</p>
      <label>New username
        <input required pattern="[A-Za-z0-9_\-]{3,32}" minLength={3} maxLength={32} autoComplete="off"
          title="3–32 letters, numbers, underscores or hyphens" value={name} disabled={busy}
          onChange={event=>{setName(event.target.value);setInvite(null);setNotice('')}}/>
      </label>
      <div className="inviteActions">
        <button className="primary" disabled={busy}>Create invitation</button>
        <button className="secondary" value="revoke" disabled={busy}>Revoke invitation</button>
      </div>
      {invite && <div role="status">
        <p>Share this code privately with <b>{invite.username}</b>. They can choose Sign up on the workspace sign-in page. The code works once and expires {new Date(invite.expires_at).toLocaleString()}.</p>
        <label>One-time code<input value={invite.code} readOnly onFocus={e=>e.target.select()}/></label>
        <button type="button" className="secondary" onClick={()=>setInvite(null)}>Hide code</button>
      </div>}
      {notice && <p role="status">{notice}</p>}
    </form>
  </details>
}
