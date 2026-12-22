import Blueprint from './Blueprint'
import BrandLogo from './BrandLogo'
import CasePreview, { type Sample } from './preview'
import MarketingNav from './MarketingNav'
import MotionReveal from './MotionReveal'

export const dynamic = 'force-dynamic'

async function getExample(): Promise<Sample | null> {
  try {
    const api = process.env.REFUNDTRACE_API_URL || 'http://127.0.0.1:8100'
    const response = await fetch(api+'/v1/preview/0482', {
      cache: 'no-store', signal: AbortSignal.timeout(3000)
    })
    if (!response.ok) return null
    const data = await response.json()
    return data.synthetic === true && data.ticket === '0482' && data.scenarios?.length ? data : null
  } catch {
    return null
  }
}

export default async function Page() {
  const sample = await getExample()
  return <div className="marketing">
    <MotionReveal/>
    <MarketingNav/>
    <main className="marketingMain">
      <section className="heroSection">
        <div className="heroCopy" data-reveal="up"><div className="heroEyebrow"><i/> REFUND OPERATIONS / CASE 0482</div><h1>The promise<br/>meets the <em>ledger.</em></h1><p className="heroLead">A support ticket says “refunded.” The payment record says otherwise. RefundTrace connects the evidence, calculates what remains, and puts the next action in human hands.</p><div className="heroActions"><a className="solidAction" href="/workspace">Review a case <span>↗</span></a><a className="textAction" href="#how-it-works">See how it works <span>↓</span></a></div><div className="heroFootnote"><span className="miniPulse"/> SYNTHETIC CASE · NO MONEY MOVES</div></div>
        <Blueprint/>
        <div className="heroSideNote">PAYMENT<br/>TRACE / 01</div>
      </section>
      <div className="signalRule"><span>SUPPORT PROMISE</span><i/><span>PROVIDER EVIDENCE</span><i/><span>REVIEWER DECISION</span></div>
      <section className="offerSection" id="what-we-do">
        <div className="offerHeading" data-reveal="up"><div><span className="sectionIndex">WHAT WE DO / REFUND OPERATIONS</span><h2>Find the truth between<br/><em>“refunded” and refunded.</em></h2></div><p>RefundTrace checks the customer conversation against payment evidence, so teams can resolve the mismatch with a clear amount, a clear reason, and a reviewable next step.</p></div>
        <div className="offerBoard">
          <div className="offerTraceCard" data-reveal="up" data-reveal-delay="1">
            <div className="offerTraceHead"><span><i/> ONE REFUND / TWO SYSTEMS</span><b>TRACE 0482</b></div>
            <div className="offerEvidencePair">
              <article className="offerEvidence offerEvidence--support"><span>01 / SUPPORT · TICKET #0482</span><strong>“Your refund<br/>went through.”</strong><small>DEC 01 · 09:18 UTC</small><i className="offerSourceMark">↗</i></article>
              <article className="offerEvidence offerEvidence--provider"><span>02 / PAYMENT · PROVIDER EVENT</span><strong>Refund failed</strong><small>DEC 02 · 14:06 UTC</small><b className="offerFailedTag">FAILED · ₹2,400</b></article>
            </div>
            <div className="offerJoin"><span/><small>LINKED TO ONE REFUND OBLIGATION</small><span/></div>
            <div className="offerDecision"><div className="offerDecisionMark">!</div><div><small>RECONCILED STATUS</small><strong>Needs human review</strong><span>₹2,400 remains unresolved</span></div><a href="#case">Inspect this case ↗</a></div>
          </div>
          <div className="offerCapabilities" data-reveal="up" data-reveal-delay="2">
            <article><span className="capabilityIndex">01</span><div><small>CONNECT</small><h3>Join the records</h3><p>Bring the support promise and payment attempts into one chronological evidence trail.</p></div><span className="capabilityGlyph capabilityGlyph--join" aria-hidden="true"><i/><i/><i/></span></article>
            <article><span className="capabilityIndex">02</span><div><small>RECONCILE</small><h3>Calculate the real remainder</h3><p>Count verified refunds once. Show exactly what remains when a retry fails or only part of the amount returns.</p></div><span className="capabilityGlyph capabilityGlyph--balance" aria-hidden="true">₹</span></article>
            <article><span className="capabilityIndex">03</span><div><small>RESOLVE</small><h3>Keep a reviewer in control</h3><p>Prepare an evidence-backed draft, require approval, and preserve the decision in the audit trail.</p></div><span className="capabilityGlyph capabilityGlyph--review" aria-hidden="true">✓</span></article>
          </div>
        </div>
      </section>
      <section className="workflowSection" id="how-it-works">
        <div className="workflowHeading" data-reveal="up"><div><span className="sectionIndex">HOW IT WORKS / FOUR CLEAR STEPS</span><h2>From scattered events<br/>to <em>a defensible next step.</em></h2></div><p>Automation does the careful comparison. A person still owns the customer-facing decision.</p></div>
        <div className="workflowSteps">
          <article className="workflowStep" data-reveal="up"><div className="workflowStepHead"><span>01</span><small>INGEST</small><i>↘</i></div><div className="workflowMini workflowMini--ingest"><span>SUPPORT <b>Refund promised</b></span><span>STRIPE <b>refund.failed</b></span></div><h3>Bring in the evidence</h3><p>Read the ticket and signed payment events, then normalize them into one case timeline.</p></article>
          <article className="workflowStep" data-reveal="up" data-reveal-delay="1"><div className="workflowStepHead"><span>02</span><small>LINK</small><i>↘</i></div><div className="workflowMini workflowMini--link"><b>ATTEMPT 01 <i>FAILED</i></b><span>↕</span><b>REFUND <i>#0482</i></b></div><h3>Match each attempt</h3><p>Group retries under one refund obligation and ignore duplicate delivery of the same event.</p></article>
          <article className="workflowStep" data-reveal="up" data-reveal-delay="2"><div className="workflowStepHead"><span>03</span><small>RECONCILE</small><i>↘</i></div><div className="workflowMini workflowMini--math"><span>REQUESTED <b>₹2,400</b></span><span>VERIFIED <b>₹0</b></span><strong>OPEN <b>₹2,400</b></strong></div><h3>Calculate what remains</h3><p>Use verified payment outcomes to calculate the outstanding amount and explain the mismatch.</p></article>
          <article className="workflowStep" data-reveal="up" data-reveal-delay="3"><div className="workflowStepHead"><span>04</span><small>REVIEW</small><i>✓</i></div><div className="workflowMini workflowMini--review"><span>RECOMMENDATION <b>Check failed refund</b></span><strong>APPROVAL REQUIRED</strong></div><h3>Let a person decide</h3><p>Save the sourced recommendation as a draft. A reviewer approves the next action and leaves an audit record.</p></article>
        </div>
        <a className="workflowCaseLink" href="#case">See the steps on a synthetic case <span>↗</span></a>
      </section>
      <section className="caseSection" id="case"><div className="caseIntro" data-reveal="up"><span className="sectionIndex">INTERACTIVE CASE / 0482</span><h2>Change one fact.<br/><em>See the balance change.</em></h2><p>A ₹2,400 refund appears complete in a closed support thread. Explore how a failed attempt, replacement, or unavailable provider changes the reviewer’s decision.</p><div className="caseSafety">ALL RECORDS BELOW ARE FICTIONAL <span>·</span> READ-ONLY EXAMPLE</div></div><div className="casePreviewReveal" data-reveal="up" data-reveal-delay="1">{sample?<CasePreview sample={sample}/>:<div className="sampleUnavailable">The case preview is unavailable. Start the local API and reload.</div>}</div></section>
      <section className="journalSection" id="blog">
        <div className="journalHeading" data-reveal="up"><div><span className="sectionIndex">THE REFUND DESK / FIELD NOTES</span><h2>Practical notes for<br/><em>messy payment moments.</em></h2></div><p>Short, plain-language explainers on the small details that make refund operations hard to trust.</p></div>
        <div className="journalGrid">
          <article className="journalCard" data-reveal="up">
            <div className="journalArt journalArt--promise" aria-hidden="true"><span className="journalArtLabel">SUPPORT THREAD / #0482</span><strong>“REFUND<br/>COMPLETED”</strong><div className="journalSlip"><small>PROVIDER LEDGER</small><b>STATUS <i>FAILED</i></b><span>Mismatch detected <em>↗</em></span></div></div>
            <div className="journalCardBody"><div className="journalMeta"><span>OPERATIONS</span><span>05 MIN READ</span></div><h3>When “refunded” and refunded mean different things</h3><p>Why customer conversations and payment state drift apart, and how to trace the moment they diverged.</p><details><summary>Read field note <span>＋</span></summary><div className="journalArticle"><p>A support reply records what someone believed had happened. A processor event records what the payment system confirmed. When those timelines disagree, the safest starting point is the original refund obligation and every distinct attempt attached to it.</p><p>Put both records side by side, preserve their timestamps, and make the mismatch explicit. That gives the reviewer a concrete question to answer instead of another vague “refund pending” status.</p></div></details></div>
          </article>
          <article className="journalCard" data-reveal="up" data-reveal-delay="1">
            <div className="journalArt journalArt--retries" aria-hidden="true"><span className="journalArtLabel">ONE OBLIGATION / THREE EVENTS</span><div className="journalEvent"><i/>attempt_01 <b>failed</b></div><div className="journalEvent"><i/>webhook retry <b>duplicate</b></div><div className="journalEvent"><i/>attempt_02 <b>pending</b></div><div className="journalEventRail"/></div>
            <div className="journalCardBody"><div className="journalMeta"><span>PAYMENTS</span><span>06 MIN READ</span></div><h3>Retries are events, not extra refunds</h3><p>A simple way to tell a repeated notification from a genuinely new payment attempt.</p><details><summary>Read field note <span>＋</span></summary><div className="journalArticle"><p>Webhook delivery can repeat even when the payment event did not. Counting every delivery as a fresh refund attempt inflates totals and can hide the real state of an obligation.</p><p>Use stable provider event identifiers to deduplicate delivery, then keep distinct payment attempts separate. One answers “did we process this event before?” The other answers “how many refund attempts actually happened?”</p></div></details></div>
          </article>
          <article className="journalCard" data-reveal="up" data-reveal-delay="2">
            <div className="journalArt journalArt--ai" aria-hidden="true"><span className="journalArtLabel">AI REVIEW / SOURCE CHECK</span><div className="journalAiReply"><span>RECOMMENDATION</span><b>Ask a reviewer to verify the failed refund.</b><small>WHY THIS WAS SUGGESTED</small><i>● Ticket message · Dec 01</i><i>● Provider event · Dec 02</i></div></div>
            <div className="journalCardBody"><div className="journalMeta"><span>AI SYSTEMS</span><span>07 MIN READ</span></div><h3>Useful AI shows its receipts</h3><p>What makes an operational recommendation reviewable: evidence, uncertainty, and a human owner.</p><details><summary>Read field note <span>＋</span></summary><div className="journalArticle"><p>A confident-sounding answer is not enough for an action that affects a customer. The recommendation should point to the ticket line, payment event, and policy passage that support it.</p><p>When a source is missing or contradictory, the system should say so and route the case to a person. That makes uncertainty visible and gives teams a way to evaluate whether the AI is helping.</p></div></details></div>
          </article>
        </div>
      </section>
      <section className="closingSection" data-reveal="up"><div><span className="sectionIndex">BUILT FOR THE MOMENT AFTER “DONE”</span><h2>Make the next step<br/><em>traceable.</em></h2></div><a className="solidAction" href="/workspace">Enter the review workspace <span>↗</span></a></section>
    </main>
    <footer className="marketingFooter"><a className="brandLockup" href="/" aria-label="Tracedot home"><BrandLogo/></a><span>LOCAL SYNTHETIC DEMO / NO PAYMENT OR CUSTOMER MESSAGE IS SENT</span><a href="/workspace">Workspace ↗</a></footer>
  </div>
}
