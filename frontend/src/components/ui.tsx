import { AlertTriangle, Loader2, X } from 'lucide-react'
import {
  createContext, useCallback, useContext, useEffect, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react'
import type { ApiError } from '../lib/api'
import { cx } from '../lib/format'

// --------------------------------------------------------------------------- buttons
type Variant = 'primary' | 'secondary' | 'danger' | 'ghost'
const variants: Record<Variant, string> = {
  primary: 'bg-ink text-white hover:bg-ink-soft disabled:bg-ink/50',
  secondary: 'bg-surface text-ink border border-rule hover:border-ink/40 disabled:text-muted',
  danger: 'bg-danger text-white hover:bg-danger/90 disabled:bg-danger/50',
  ghost: 'text-ink hover:bg-ink/5 disabled:text-muted',
}

export function Button({ variant = 'primary', busy, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={rest.disabled || busy}
      className={cx('inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-sm font-semibold',
        'transition-colors disabled:cursor-not-allowed', variants[variant], className)}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

// --------------------------------------------------------------------------- feedback
export function Spinner({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-8 text-muted">
      <Loader2 className="size-5 animate-spin" aria-hidden /> {label}…
    </div>
  )
}

interface MysqlDetails { mysql_errno?: number; failed_id?: string }

export function ErrorBanner({ error, onRetry, onDismiss }:
  { error: ApiError | null | undefined; onRetry?: () => void; onDismiss?: () => void }) {
  if (!error) return null
  const details = (error.details ?? {}) as MysqlDetails
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
      <div className="flex-1">
        <p className="font-semibold text-danger">{error.message}</p>
        <p className="mt-0.5 text-xs text-muted">
          {error.status ? `HTTP ${error.status}` : 'No response'} · {error.code}
          {details.mysql_errno ? ` · MySQL error ${details.mysql_errno}` : ''}
          {details.failed_id ? ` · row ${details.failed_id}` : ''}
          {error.requestId ? ` · request ${error.requestId.slice(0, 8)}` : ''}
        </p>
      </div>
      {onRetry && <Button variant="secondary" onClick={onRetry}>Retry</Button>}
      {onDismiss && (
        <button type="button" onClick={onDismiss} aria-label="Dismiss error" className="rounded p-1 hover:bg-danger/10">
          <X className="size-4" />
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-rule px-6 py-10 text-center">
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1 text-sm text-muted">{children}</div>}
    </div>
  )
}

// --------------------------------------------------------------------------- forms
export function Field({ label, hint, error, required, group, children }:
  { label: string; hint?: string | null; error?: string; required?: boolean; group?: boolean; children: ReactNode }) {
  const caption = <>{label}{required && <span className="text-danger" aria-hidden> *</span>}</>
  const notes = <>
    {hint && !error && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    {error && <span className="mt-1 block text-xs font-medium text-danger">{error}</span>}
  </>
  if (group) {
    return (
      <fieldset className="block min-w-0 text-sm">
        <legend className="mb-1 block font-medium">{caption}</legend>
        {children}
        {notes}
      </fieldset>
    )
  }
  // hint and error stay outside the <label>, so the control's accessible name is just the label text
  return (
    <div className="block min-w-0 text-sm">
      <label className="block">
        <span className="mb-1 block font-medium">{caption}</span>
        {children}
      </label>
      {notes}
    </div>
  )
}

const control = 'w-full rounded-md border border-rule bg-surface px-3 py-2 text-sm text-ink placeholder:text-muted/70 ' +
  'focus:border-teal focus:outline-none focus:ring-2 focus:ring-teal/20 disabled:bg-paper'

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(control, props.className)} />
}
export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cx(control, props.className)} />
}
export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cx(control, props.className)} />
}

export interface Choice {
  value: string
  label: string
}

/** A row of radio buttons; every choice comes from the caller (schema / API data). */
export function RadioGroup({ name, choices, value, onChange, disabled }:
  { name: string; choices: Choice[]; value: string; onChange: (value: string) => void; disabled?: boolean }) {
  return (
    <div role="radiogroup" className="flex flex-wrap gap-x-4 gap-y-1.5">
      {choices.map((c) => (
        <label key={c.value} className="inline-flex cursor-pointer items-center gap-1.5 text-sm">
          <input type="radio" name={name} value={c.value} checked={value === c.value} disabled={disabled}
            onChange={() => onChange(c.value)} className="size-4 accent-teal" />
          {c.label}
        </label>
      ))}
    </div>
  )
}

export function Checkbox({ checked, onChange, label, indeterminate, ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'type'> &
  { checked: boolean; onChange: (checked: boolean) => void; label?: ReactNode; indeterminate?: boolean }) {
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = Boolean(indeterminate)
  }, [indeterminate])
  const box = <input ref={ref} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)}
    {...rest} className={cx('size-4 cursor-pointer accent-teal', rest.className)} />
  if (!label) return box
  return <label className="inline-flex cursor-pointer items-center gap-2 text-sm">{box}{label}</label>
}

// --------------------------------------------------------------------------- modal
export function Modal({ open, title, onClose, children, footer, wide }:
  { open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    ref.current?.focus()
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/40 p-4 sm:p-10"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
        className={cx('w-full rounded-lg bg-surface shadow-xl', wide ? 'max-w-3xl' : 'max-w-lg')}>
        <div className="flex items-center justify-between border-b border-rule px-5 py-3">
          <h2 className="font-semibold">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded p-1 hover:bg-ink/5">
            <X className="size-4" />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-rule px-5 py-3">{footer}</div>}
      </div>
    </div>
  )
}

// --------------------------------------------------------------------------- toasts
interface Toast { id: number; tone: 'success' | 'error'; text: string }
const ToastContext = createContext<(tone: Toast['tone'], text: string) => void>(() => undefined)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const push = useCallback((tone: Toast['tone'], text: string) => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t, { id, tone, text }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500)
  }, [])
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div aria-live="polite" className="fixed right-4 bottom-4 z-[60] flex w-80 flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} className={cx('rounded-md px-4 py-3 text-sm font-medium shadow-lg',
            t.tone === 'success' ? 'bg-ink text-white' : 'bg-danger text-white')}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export const useToast = () => useContext(ToastContext)

// --------------------------------------------------------------------------- pagination
export function Pagination({ page, pageSize, total, sizes, onPage, onPageSize }:
  { page: number; pageSize: number; total: number; sizes: number[]; onPage: (p: number) => void;
    onPageSize: (size: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm text-muted">
      <span>{total.toLocaleString()} rows · page {page} of {pages.toLocaleString()}</span>
      <div className="flex items-center gap-2">
        <label className="flex items-center gap-2 whitespace-nowrap">
          Rows per page
          <Select aria-label="Rows per page" className="w-20 py-1.5" value={pageSize}
            onChange={(e) => onPageSize(Number(e.target.value))}>
            {sizes.map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </label>
        <Button variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
        <Button variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
      </div>
    </div>
  )
}
