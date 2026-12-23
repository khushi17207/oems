import { useMemo, useState, type FormEvent } from 'react'
import type { ApiError } from '../../lib/api'
import type { Cell, ColumnMeta, EntitySchema, Row } from '../../lib/types'
import { Button, ErrorBanner, Field, Modal } from '../ui'
import { toApiValue, toFormValue, validate, type FormValue } from '../../lib/formValues'
import { parseOptions, useReferencedQuestion } from '../../lib/questionRules'
import { AnswerPicker, OptionsEditor } from './ChoiceFields'
import { ColumnInput } from './inputs'

type Values = Record<string, FormValue>

/** Columns the form shows: on insert only writable ones, on edit everything (read-only ones disabled). */
function formColumns(schema: EntitySchema, editing: boolean): ColumnMeta[] {
  return schema.columns.filter((c) => (editing ? !c.auto || !c.primary_key : !c.auto && !c.readonly))
}

function isLocked(column: ColumnMeta, editing: boolean): boolean {
  return column.auto || column.readonly || (editing && column.primary_key)
}

function initialValues(columns: ColumnMeta[], row: Row | null, defaults: Record<string, string>): Values {
  return Object.fromEntries(columns.map((c) => [c.name, toFormValue(c, row ? row[c.name] : defaults[c.name])]))
}

/**
 * Insert / edit form generated from the table's columns. ENUM -> radios (dropdown when long),
 * FK -> dropdown of the referenced rows, TINYINT(1) -> checkbox, DATETIME -> datetime input.
 * For question-like entities the CHECK-constraint rules drive an options editor and answer radios.
 */
export function RecordForm({ schema, row, defaults, busy, error, onClose, onSubmit, onDismissError }:
  { schema: EntitySchema; row: Row | null; defaults: Record<string, string>; busy: boolean; error: ApiError | null;
    onClose: () => void;
    onSubmit: (values: Record<string, Cell>) => void; onDismissError: () => void }) {
  const editing = row !== null
  const columns = useMemo(() => formColumns(schema, editing), [schema, editing])
  const [initial] = useState(() => initialValues(columns, row, editing ? {} : defaults))
  const [values, setValues] = useState<Values>(initial)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [notice, setNotice] = useState<string | null>(null)
  const rules = schema.choice_rules
  const set = (name: string, value: FormValue) => setValues((v) => ({ ...v, [name]: value }))
  const text = (name: string | null | undefined) => (name ? String(values[name] ?? '') : '')

  // Where does the answer column take its choices from?
  const ownType = rules && !rules.question_column && rules.type_column ? text(rules.type_column) : null
  const referenced = useReferencedQuestion(schema, rules, text(rules?.question_column))
  const kind = rules ? (rules.question_column ? referenced?.type ?? null : ownType) : null
  const usesOptions = Boolean(rules?.options_type && kind === rules.options_type)
  const usesTrueFalse = Boolean(rules?.true_false_type && kind === rules.true_false_type)
  const noKey = Boolean(rules?.no_key_type && kind === rules.no_key_type && !rules.question_column)
  const ownOptions = rules?.options_column && !rules.question_column ? parseOptions(text(rules.options_column)) : []

  const hidden = (name: string): boolean => {
    if (!rules || rules.question_column) return false
    if (name === rules.options_column) return !usesOptions
    if (name === rules.answer_column) return noKey
    return false
  }
  const visible = columns.filter((c) => !hidden(c.name))

  function payload(): Record<string, Cell> | null {
    const nextErrors: Record<string, string> = {}
    const out: Record<string, Cell> = {}
    for (const column of visible) {
      if (isLocked(column, editing)) continue
      if (usesOptions && column.name === rules?.options_column && !rules.question_column) continue
      const value = values[column.name]
      const problem = validate(column, value, editing)
      if (problem) {
        nextErrors[column.name] = problem
        continue
      }
      if (column.write_only && value === '') continue
      if (editing && value === initial[column.name]) continue
      const apiValue = toApiValue(column, value)
      if (!editing && apiValue === null) continue
      out[column.name] = apiValue
    }
    if (rules && !rules.question_column) {
      // Columns hidden by the question type are cleared, so the CHECK constraints are satisfied.
      for (const name of [rules.options_column, rules.answer_column]) {
        if (name && hidden(name) && editing && initial[name] !== '') out[name] = null
      }
      if (usesOptions && rules.options_column) {
        const list = ownOptions.map((o) => o.trim()).filter(Boolean)
        if (list.length === 0) nextErrors[rules.options_column] = 'Add at least one option.'
        else if (!text(rules.answer_column)) nextErrors[rules.answer_column] = 'Select the correct option.'
        if (!editing || JSON.stringify(list) !== JSON.stringify(parseOptions(String(initial[rules.options_column]))))
          out[rules.options_column] = list
      }
    }
    setErrors(nextErrors)
    return Object.keys(nextErrors).length ? null : out
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    setNotice(null)
    const data = payload()
    if (!data) return
    if (editing && Object.keys(data).length === 0) {
      setNotice('Nothing has changed.')
      return
    }
    onSubmit(data)
  }

  function control(column: ColumnMeta) {
    const locked = isLocked(column, editing)
    const name = column.name
    if (rules && !locked) {
      if (!rules.question_column && name === rules.options_column && usesOptions) {
        return <OptionsEditor name={`${schema.entity}-correct`} options={ownOptions}
          correct={text(rules.answer_column)} onChange={(opts, correct) => {
            set(name, JSON.stringify(opts))
            set(rules.answer_column, correct)
          }} />
      }
      if (name === rules.answer_column && !usesOptions && usesTrueFalse) {
        return <AnswerPicker name={`${schema.entity}-${name}`} label={column.label} value={text(name)}
          choices={rules.true_false_values} onChange={(v) => set(name, v)}
          allowEmpty={Boolean(rules.question_column)} />
      }
      if (name === rules.answer_column && rules.question_column && usesOptions && referenced) {
        return <AnswerPicker name={`${schema.entity}-${name}`} label={column.label} value={text(name)}
          choices={referenced.options} onChange={(v) => set(name, v)} allowEmpty />
      }
      if (name === rules.answer_column && !rules.question_column && usesOptions) {
        return <p className="rounded-md border border-rule bg-paper px-3 py-2 text-sm">
          {text(name) || <span className="text-muted">Pick the correct option above.</span>}
        </p>
      }
    }
    return <ColumnInput column={column} value={values[name]} onChange={(v) => set(name, v)}
      idPrefix={schema.entity} disabled={locked} editing={editing} />
  }

  return (
    <Modal open wide title={row ? `Edit ${schema.label} #${row._id}` : `Add ${schema.label}`} onClose={onClose}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button type="submit" form="record-form" busy={busy}>{editing ? 'Save changes' : 'Insert row'}</Button>
      </>}>
      <form id="record-form" noValidate onSubmit={submit} className="space-y-4">
        <ErrorBanner error={error} onDismiss={onDismissError} />
        {notice && <p role="status" className="text-sm text-muted">{notice}</p>}
        <div className="grid gap-4 sm:grid-cols-2">
          {visible.map((column) => {
            const wide = column.input === 'textarea' || column.input === 'json'
              || (rules !== null && (column.name === rules.options_column || column.name === rules.answer_column))
            const group = column.input === 'enum' || column.name === rules?.answer_column
              || column.name === rules?.options_column
            return (
              <div key={column.name} className={wide ? 'sm:col-span-2' : undefined}>
                {column.input === 'boolean' ? (
                  <div className="pt-6">{control(column)}</div>
                ) : (
                  <Field label={column.label} required={column.required && !isLocked(column, editing)
                    && !(column.write_only && editing)} hint={column.note} error={errors[column.name]} group={group}>
                    {control(column)}
                  </Field>
                )}
              </div>
            )
          })}
        </div>
      </form>
    </Modal>
  )
}
