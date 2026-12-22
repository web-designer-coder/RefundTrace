'use client'

import { useEffect, useState } from 'react'
import BrandLogo from './BrandLogo'

const sections = [
  { id: 'what-we-do', number: '01', label: 'What we do' },
  { id: 'how-it-works', number: '02', label: 'How it works' },
  { id: 'blog', number: '03', label: 'Blog' },
]

export default function MarketingNav() {
  const [activeSection, setActiveSection] = useState('')

  useEffect(() => {
    const targets = sections
      .map(({ id }) => document.getElementById(id))
      .filter((target): target is HTMLElement => target !== null)

    const observer = new IntersectionObserver((entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0]

      if (visible) setActiveSection(visible.target.id)
    }, { rootMargin: '-22% 0px -60% 0px', threshold: [0, 0.15, 0.35, 0.6] })

    targets.forEach((target) => observer.observe(target))

    let frame = 0
    const updateProgress = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const root = document.documentElement
        const maxScroll = root.scrollHeight - window.innerHeight
        const progress = maxScroll > 0 ? Math.min(window.scrollY / maxScroll, 1) : 0
        root.style.setProperty('--page-progress', `${progress * 100}%`)
      })
    }

    updateProgress()
    window.addEventListener('scroll', updateProgress, { passive: true })
    window.addEventListener('resize', updateProgress)

    return () => {
      observer.disconnect()
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', updateProgress)
      window.removeEventListener('resize', updateProgress)
      document.documentElement.style.removeProperty('--page-progress')
    }
  }, [])

  return <header className="marketingNav">
    <div className="navInner">
      <a className="brandLockup" href="/" aria-label="Tracedot home"><BrandLogo/></a>
      <nav className="siteNav" aria-label="Main navigation">
        {sections.map(({ id, number, label }) => <a
          key={id}
          href={`#${id}`}
          data-active={activeSection === id}
          aria-current={activeSection === id ? 'location' : undefined}
        >
          <span className="navLinkIndex">{number}</span>
          <span className="navLinkText">{label}</span>
          <span className="navLinkArrow" aria-hidden="true">↘</span>
        </a>)}
      </nav>
      <a className="navAction" href="/workspace">
        <span className="navActionCopy"><small>REFUNDTRACE / REVIEW</small><strong>Open workspace</strong></span>
        <span className="navActionIcon" aria-hidden="true"><svg viewBox="0 0 20 20" focusable="false"><path d="M5 15 15 5M6 5h9v9" /></svg></span>
      </a>
    </div>
    <div className="navScrollTrack" aria-hidden="true"/>
  </header>
}
