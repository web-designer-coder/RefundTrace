'use client'

import { useEffect, useRef, useState } from 'react'

const REVEAL_SECONDS = 2

export default function BrandLogo() {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [revealed, setRevealed] = useState(false)

  useEffect(() => {
    const video = videoRef.current
    if (!video) return

    let disposed = false
    let onLoadedMetadata: (() => void) | undefined

    const showFinalFrame = () => {
      const seekToFinalFrame = () => {
        if (disposed) return
        video.pause()
        video.currentTime = Math.min(REVEAL_SECONDS, video.duration)
        setRevealed(true)
      }

      if (video.readyState >= 1 && Number.isFinite(video.duration)) seekToFinalFrame()
      else {
        onLoadedMetadata = seekToFinalFrame
        video.addEventListener('loadedmetadata', seekToFinalFrame, { once: true })
      }
    }

    const stopAfterReveal = () => {
      if (video.currentTime < REVEAL_SECONDS) return
      video.pause()
      video.currentTime = Math.min(REVEAL_SECONDS, video.duration)
      setRevealed(true)
      video.removeEventListener('timeupdate', stopAfterReveal)
    }

    video.currentTime = 0

    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      showFinalFrame()
    } else {
      video.addEventListener('timeupdate', stopAfterReveal)
      void video.play().catch(showFinalFrame)
    }

    return () => {
      disposed = true
      video.pause()
      video.removeEventListener('timeupdate', stopAfterReveal)
      if (onLoadedMetadata) video.removeEventListener('loadedmetadata', onLoadedMetadata)
    }
  }, [])

  return <span className="brandLogoViewport" data-revealed={revealed} aria-hidden="true">
    <video
      ref={videoRef}
      className="brandLogoVideo"
      src="/brand/tracedot-reveal.mp4"
      muted
      playsInline
      preload="auto"
    />
    <span className="brandLogoAccent" />
  </span>
}
