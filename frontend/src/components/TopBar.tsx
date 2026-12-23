import { LogOut } from 'lucide-react'
import { useAuth } from '../lib/auth'
import { Button } from './ui'

/** The dark bar at the top of every signed-in page. */
export function TopBar({ title = 'OEMS Dashboard' }: { title?: string }) {
  const { user, logout } = useAuth()
  return (
    <header className="bg-ink text-white">
      <div className="mx-auto flex max-w-[110rem] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <span className="grid size-8 place-items-center rounded-full bg-bubble font-bold text-ink" aria-hidden>O</span>
          <div>
            <div className="font-bold leading-tight">{title}</div>
            <div className="text-xs text-white/70">Online Examination Management System</div>
          </div>
        </div>
        <div className="flex items-center gap-3 text-sm">
          <span>{user?.name} <span className="rounded bg-white/15 px-1.5 py-0.5 text-xs font-semibold">{user?.role}</span></span>
          <Button variant="ghost" className="text-white hover:bg-white/10" onClick={logout}>
            <LogOut className="size-4" aria-hidden /> Sign out
          </Button>
        </div>
      </div>
    </header>
  )
}
