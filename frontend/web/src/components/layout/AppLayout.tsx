import { Outlet } from 'react-router-dom'
import { TopBar } from './TopBar'

/** Top-nav shell: sticky bar + a centered main content rail. */
export function AppLayout() {
  return (
    <>
      <TopBar />
      <main className="max-w-[1140px] mx-auto px-7 py-8">
        <Outlet />
      </main>
      <footer className="font-mono text-[10.5px] text-faint text-center py-[22px] pb-[50px] tracking-[0.5px]">
        opiko // retrieval inspector · route · pre_retrieve · retrieve · refine
      </footer>
    </>
  )
}
