import type { Metadata, Viewport } from 'next'
import { Space_Mono, Syne } from 'next/font/google'
import './globals.css'
const spaceMono = Space_Mono({ subsets:['latin'], weight:['400','700'], style:['normal','italic'], variable:'--font-mono', display:'swap' })
const syne = Syne({ subsets:['latin'], weight:['400','600','700','800'], variable:'--font-sans', display:'swap' })
export const metadata: Metadata = { title:'PHANTOM SENSE', description:'5 new senses for your Android phone' }
export const viewport: Viewport = { width:'device-width', initialScale:1, maximumScale:1, themeColor:'#070b14' }
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${spaceMono.variable} ${syne.variable}`}>
      <body className="bg-bg text-text antialiased select-none">{children}</body>
    </html>
  )
}
