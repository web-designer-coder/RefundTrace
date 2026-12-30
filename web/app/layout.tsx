import localFont from 'next/font/local'
import type { ReactNode } from 'react'
import './theme.css'

const geist = localFont({src:'../../fonts/geist.woff2',weight:'100 900',variable:'--geist'})
const mono = localFont({src:'../../fonts/geist-mono.woff2',weight:'100 900',variable:'--mono'})
export const metadata = {
  title: 'RefundTrace',
  description: 'Trace refund evidence, investigate payment mismatches and review the next action.',
  icons: {
    icon: [
      { url: '/favicon.ico?v=1', sizes: '16x16 32x32 48x48', type: 'image/x-icon' },
      { url: '/brand/tracedot-icon.png?v=1', sizes: '192x192', type: 'image/png' },
    ],
    apple: [{ url: '/brand/tracedot-apple.png?v=1', sizes: '180x180', type: 'image/png' }],
  },
}

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en"><body className={geist.variable+' '+mono.variable}>{children}</body></html>
}

