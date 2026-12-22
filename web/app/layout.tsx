import localFont from 'next/font/local'
import type { ReactNode } from 'react'
import './theme.css'

const geist = localFont({src:'../../fonts/geist.woff2',weight:'100 900',variable:'--geist'})
const mono = localFont({src:'../../fonts/geist-mono.woff2',weight:'100 900',variable:'--mono'})
export const metadata = { title: 'RefundTrace · Case 0482', description: 'Read-only project preview with synthetic refund scenarios.' }

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en"><body className={geist.variable+' '+mono.variable}>{children}</body></html>
}

