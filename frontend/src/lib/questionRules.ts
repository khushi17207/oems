import { get, qs } from './api'
import { useLoad } from './hooks'
import type { Cell, ChoiceRules, EntitySchema, RowsPage } from './types'

/** Parses the JSON text kept in the form for an options column. */
export function parseOptions(text: string): string[] {
  try {
    const parsed: unknown = JSON.parse(text)
    return Array.isArray(parsed) ? parsed.map((o) => String(o)) : []
  } catch {
    return []
  }
}

export interface QuestionKind {
  type: string | null
  options: string[]
}

/**
 * For an entity whose answer column refers to another row's question (answers.question_id),
 * load that question's type and options so the answer can be picked from them.
 */
export function useReferencedQuestion(schema: EntitySchema, rules: ChoiceRules | null,
  questionId: string): QuestionKind | null {
  const column = rules?.question_column ? schema.columns.find((c) => c.name === rules.question_column) : undefined
  const target = column?.fk?.entity ?? null
  const { data: targetSchema } = useLoad(
    () => (target ? get<EntitySchema>(`/entities/${target}/schema`) : Promise.resolve(null)), [target])
  const key = targetSchema?.primary_key[0]
  const { data } = useLoad(
    () => (target && key && questionId
      ? get<RowsPage>(`/entities/${target}/rows${qs({ [`f.${key}`]: questionId, page_size: 1 })}`)
      : Promise.resolve(null)),
    [target, key, questionId],
  )
  const row = data?.rows[0]
  if (!rules || !row) return null
  const options = rules.options_column ? row[rules.options_column] : null
  return {
    type: rules.type_column ? (row[rules.type_column] as string | null) ?? null : null,
    options: Array.isArray(options) ? (options as Cell[]).map((o) => String(o)) : [],
  }
}
