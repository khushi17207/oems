import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Button, Input, RadioGroup, type Choice } from '../ui'

const OTHER = '\u0000other'

/**
 * The options list of a multiple-choice question, with a radio button marking the correct one.
 * Which question type uses it, and which columns it fills, come from the CHECK constraints.
 */
export function OptionsEditor({ name, options, correct, onChange }:
  { name: string; options: string[]; correct: string; onChange: (options: string[], correct: string) => void }) {
  const update = (index: number, text: string) => {
    const next = options.map((o, i) => (i === index ? text : o))
    onChange(next, options[index] === correct ? text : correct)
  }
  const remove = (index: number) => {
    const next = options.filter((_, i) => i !== index)
    onChange(next, options[index] === correct ? '' : correct)
  }
  return (
    <div className="space-y-2">
      {options.map((option, i) => (
        <div key={i} className="flex items-center gap-2">
          <input type="radio" name={name} aria-label={`Option ${i + 1} is correct`} className="size-4 accent-teal"
            checked={option !== '' && option === correct} onChange={() => onChange(options, option)} />
          <Input aria-label={`Option ${i + 1}`} value={option} onChange={(e) => update(i, e.target.value)} />
          <button type="button" aria-label={`Remove option ${i + 1}`} onClick={() => remove(i)}
            className="rounded p-1.5 text-muted hover:bg-danger-soft hover:text-danger">
            <Trash2 className="size-4" />
          </button>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange([...options, ''], correct)}>
        <Plus className="size-4" aria-hidden /> Add option
      </Button>
      <p className="text-xs text-muted">Select the radio button next to the correct option.</p>
    </div>
  )
}

/**
 * Radio buttons for an answer value, plus an "Other value…" choice so any text can be sent
 * (MySQL triggers and CHECK constraints then decide whether it is valid).
 */
export function AnswerPicker({ name, label, choices, value, onChange, allowEmpty }:
  { name: string; label: string; choices: string[]; value: string; onChange: (value: string) => void;
    allowEmpty: boolean }) {
  const [other, setOther] = useState(value !== '' && !choices.includes(value))
  const list: Choice[] = [
    ...(allowEmpty ? [{ value: '', label: '(no answer)' }] : []),
    ...choices.map((c) => ({ value: c, label: c })),
    { value: OTHER, label: 'Other value…' },
  ]
  const selected = other ? OTHER : value
  return (
    <div className="space-y-2">
      <RadioGroup name={name} choices={list} value={selected} onChange={(v) => {
        setOther(v === OTHER)
        onChange(v === OTHER ? '' : v)
      }} />
      {other && (
        <Input aria-label={`${label} (other value)`} value={value} onChange={(e) => onChange(e.target.value)}
          placeholder="Any value — the database validates it" />
      )}
    </div>
  )
}
