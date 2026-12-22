'use client'

import { useState } from 'react'

export default function Blueprint(){
  const [hovered,setHovered]=useState(false)
  const [keyboardFocused,setKeyboardFocused]=useState(false)
  return <div
    className={'blueprintStage '+(hovered||keyboardFocused?'isExploded':'')}
    role="group" aria-label="Interactive refund evidence blueprint" tabIndex={0}
    onPointerEnter={event=>{if(event.pointerType!=='touch') setHovered(true)}}
    onPointerLeave={()=>setHovered(false)}
    onPointerCancel={()=>setHovered(false)}
    onFocus={event=>setKeyboardFocused(event.currentTarget.matches(':focus-visible'))}
    onBlur={()=>setKeyboardFocused(false)}
  >
    <div className="blueprintTop"><span>CASE 0482 / PAYMENT TRACE</span><span className="liveLabel"><i/> SIMULATED</span></div>
    <div className="blueprintCanvas">
      <svg className="traceLines" viewBox="0 0 680 520" fill="none" aria-hidden="true">
        <path pathLength={1} d="M80 118H230L340 188H565M80 255H242L340 188M80 390H230L340 188H585" stroke="currentColor" strokeWidth="1"/>
        <circle cx="80" cy="118" r="4" fill="#dc805c"/><circle cx="80" cy="255" r="4" fill="#99bdb0"/>
        <circle cx="80" cy="390" r="4" fill="#b6c8b0"/><circle cx="565" cy="188" r="4" fill="#dc805c"/>
        <circle cx="340" cy="188" r="6" fill="#e0bd90"/>
      </svg>
      <div className="traceLabels"><span>SUPPORT PROMISE <b>09:18</b></span><span>PROVIDER LEDGER <b>14:06</b></span><span>REVIEW DECISION <b>NOW</b></span></div>
      <div className="traceCard promise"><small>01 / CLOSED CONVERSATION</small><strong>“Your refund went through.”</strong><span>Support · 1 Dec, 09:18 UTC</span></div>
      <div className="traceCard ledger"><small>02 / PAYMENT PROVIDER</small><div><span>Original attempt</span><b className="fail">FAILED <i>− ₹2,400</i></b></div><div><span>Replacement</span><b className="wait">NONE FOUND</b></div></div>
      <div className="decisionNode"><span>₹</span><small>TRACE</small></div>
      <div className="traceCard decision"><small>03 / HUMAN REVIEW</small><b className="decisionStatus"><i/> NEEDS REVIEW</b><strong>₹2,400</strong><span>Verified amount · approval required</span></div>
      <div className="blueprintStamp">RT<br/>0482</div>
    </div>
    <div className="blueprintBottom"><span>ONE OBLIGATION · DISTINCT ATTEMPTS · ONE REVIEW</span></div>
  </div>
}
