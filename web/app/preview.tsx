'use client'

import { useState } from 'react'
import type fixture from '../../fixtures/0482.json'

export type Sample = typeof fixture
const currency = new Intl.NumberFormat('en-IN', {style:'currency', currency:'INR',minimumFractionDigits:0})
const money = (minor:number|null) => minor===null ? 'Unknown' : currency.format(minor/100)
const outcomes:Record<string,string> = {review:'Needs review',hold:'On hold',superseded:'Draft blocked'}

export default function CasePreview({sample}:{sample:Sample}){
  const [active, select] = useState(0)
  const scenario = sample.scenarios[active]
  return <div className="case">
    <div className="evidence">
      <div className="casebar"><span>Ticket #{sample.ticket}</span><span>{sample.order}</span></div>
      <div className="amount">{money(sample.amount_minor)}</div>
      <div className="sub">Requested refund · {sample.currency}</div>
      <ol className="timeline">
        {sample.events.map(e=><li key={e.id}>
          <small>{e.source} · {e.at.slice(8,10)} Dec · {e.at.slice(11,16)} UTC</small>
          <p>{e.source==='Support'?'“'+e.detail+'”':e.detail}</p>
        </li>)}
      </ol>
    </div>
    <div className="reviewPanel">
      <div className="casebar"><span>Scenario</span><span>Synthetic data</span></div>
      <div role="group" aria-label="Select evidence" className="choices">
        {sample.scenarios.map((s,i)=><button key={s.key} onClick={()=>select(i)} aria-pressed={i===active}>{s.label}</button>)}
      </div>
      <div aria-live="polite" className="result">
        <div className={'outcome '+scenario.expected}>{outcomes[scenario.expected]}</div>
        <h2>{money(scenario.remaining_minor)} <span>{scenario.remaining_minor===null?'balance':'unresolved'}</span></h2>
        <p>{scenario.reason}</p>
      </div>
      <small>Expected outcome · Read-only example</small>
    </div>
  </div>
}
