import { useState, type FormEvent } from 'react'
import { Button, ErrorBanner, Field, Input } from '../components/ui'
import { ApiError, get } from '../lib/api'
import { useAuth } from '../lib/auth'
import { cx } from '../lib/format'
import { useLoad } from '../lib/hooks'
import type { SignInOptions } from '../lib/types'

/** A strip of answer-sheet bubbles: the visual signature of the app (decoration only). */
function BubbleSheet() {
  const filled = [1, 3, 0, 2, 2, 1, 3, 0]
  return (
    <div className="grid w-fit grid-cols-8 gap-x-3 gap-y-2.5" aria-hidden>
      {[0, 1, 2, 3].map((r) => filled.map((f, q) => (
        <span key={`${r}-${q}`} className={cx('size-5 rounded-full border-[1.5px]',
          f === r ? 'border-bubble bg-bubble' : 'border-white/30')} />
      )))}
    </div>
  )
}

export default function Login() {
  const { login } = useAuth()
  const options = useLoad(() => get<SignInOptions>('/auth/options'), [])
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<ApiError | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const errs: Record<string, string> = {}
    if (!username.trim()) errs.username = 'Enter your username'
    if (!password) errs.password = 'Enter your password'
    setFieldErrors(errs)
    if (Object.keys(errs).length) return
    setBusy(true)
    try {
      await login(username.trim(), password)
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, 'error', String(err)))
    } finally {
      setBusy(false)
    }
  }

  const demo = options.data?.demo_accounts ?? []
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="flex flex-col justify-between bg-ink px-8 py-10 text-white sm:px-14">
        <div className="text-sm font-semibold tracking-wide text-white/70">OEMS</div>
        <div className="my-12 max-w-lg">
          <BubbleSheet />
          <h1 className="mt-10 text-4xl leading-tight font-bold tracking-tight sm:text-5xl">
            Online examinations, backed by a database you can watch.
          </h1>
          <p className="mt-4 max-w-md text-lg text-white/70">
            One administrator dashboard for students, faculty, exams and results. Every change is stored in MySQL,
            checked by its triggers, views and procedures, and written back to the editable SQL files.
          </p>
        </div>
        <p className="text-sm text-white/50">React · FastAPI · MySQL 8 (InnoDB)</p>
      </section>

      <section className="flex items-center justify-center px-6 py-10">
        <form onSubmit={submit} noValidate className="w-full max-w-sm space-y-5">
          <div>
            <h2 className="text-2xl font-bold">Sign in</h2>
            <p className="mt-1 text-sm text-muted">Administrator accounts (faculty_admin, role ADMIN).</p>
          </div>
          <Field label="Username or e-mail" error={fieldErrors.username}>
            <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
          </Field>
          <Field label="Password" error={fieldErrors.password}>
            <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password" />
          </Field>
          <ErrorBanner error={error} />
          <Button type="submit" busy={busy} className="w-full py-2.5">Sign in</Button>

          {demo.length > 0 && (
            <div className="rounded-md border border-rule bg-surface p-3 text-sm">
              <p className="font-semibold">Demo account</p>
              <p className="text-xs text-muted">Password: {demo[0].password}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {demo.map((d) => (
                  <button key={d.username} type="button"
                    className="rounded border border-rule px-2 py-1 text-xs hover:border-ink/40"
                    onClick={() => {
                      setUsername(d.username)
                      setPassword(d.password)
                      setFieldErrors({})
                    }}>
                    {d.label} · {d.username}
                  </button>
                ))}
              </div>
            </div>
          )}
        </form>
      </section>
    </div>
  )
}
