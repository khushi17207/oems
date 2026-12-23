// Shapes of the dashboard API. Every option list the UI shows comes from these
// responses (registry + information_schema + table rows) — nothing is hard-coded.

export type Cell = string | number | boolean | null | Cell[] | { [key: string]: Cell }

export interface EntityInfo {
  name: string
  label: string
  kind: 'table' | 'view' | 'audit'
  group: string
  can_write: boolean
  has_summary: boolean
  can_promote: boolean
}

export type InputKind =
  | 'enum' | 'fk' | 'boolean' | 'json' | 'datetime' | 'date'
  | 'integer' | 'decimal' | 'textarea' | 'text' | 'password'

export interface ColumnMeta {
  name: string
  label: string
  data_type: string
  column_type: string
  input: InputKind
  nullable: boolean
  default: string | null
  primary_key: boolean
  auto: boolean
  readonly: boolean
  required: boolean
  max_length: number | null
  enum_values: string[]
  fk: { entity: string; label: string; option_count: number } | null
  note: string | null
  write_only: boolean
}

export interface FilterMeta {
  column: string
  label: string
  kind: 'enum' | 'fk' | 'distinct'
}

/** Read by the backend from the CHECK constraints on `question`. */
export interface ChoiceRules {
  type_column: string | null
  options_type: string | null
  options_column: string | null
  true_false_type: string | null
  true_false_values: string[]
  no_key_type: string | null
  answer_column: string
  question_column: string | null
}

export interface EntitySchema {
  entity: string
  label: string
  table: string
  kind: EntityInfo['kind']
  primary_key: string[]
  columns: ColumnMeta[]
  filters: FilterMeta[]
  default_sort: string
  search_columns: string[]
  choice_rules: ChoiceRules | null
  page_sizes: number[]
  deletes_with: string[]      // entities MySQL deletes together with a row (ON DELETE CASCADE)
  sql_file: string | null     // editable data file in database/, e.g. students.sql
}

export interface Row {
  [column: string]: Cell | undefined
  _id: string
  _labels?: Record<string, string | null>
}

export interface RowsPage {
  entity: string
  rows: Row[]
  total: number
  page: number
  page_size: number
  sort: string
  direction: 'asc' | 'desc'
  sql: string
  params: Record<string, Cell>
}

export interface Option {
  value: string | number
  label: string
}

export interface OptionsPage {
  items: Option[]
  total: number
}

export interface Summary {
  view: string
  title: string
  label_columns: string[]
  metric_columns: string[]
  filter_column: string | null
  rows: Record<string, Cell>[]
}

export interface Statement {
  sql: string
  params: Record<string, Cell>
  rows: number
}

export interface OperationReport {
  entity: string
  action: 'insert' | 'update' | 'delete' | 'bulk_update' | 'promote' | 'load'
  affected_rows: number
  changed_ids: string[]
  statements: Statement[]
  stored_rows: Row[]
  audit_rows: Record<string, Cell>[]
  audit_total: number
  trigger_effects: { label: string; table: string; rows: Record<string, Cell>[] }[]
}

export interface RecentChange {
  entity: string
  audit_id: number
  row_id: number | null
  action: string
  changed_columns: string | null
  db_user: string
  changed_at: string
  label: string | null
}

/** Public data for the sign-in page (GET /api/auth/options). */
export interface SignInOptions {
  demo_accounts: { username: string; label: string; password: string }[]
}

/** An editable SQL data file kept in step with its table (GET /api/sql-files/{entity}). */
export interface SqlFileInfo {
  entity: string
  file: string
  path: string
  updated_at: string
  content: string
  log_file: string
  log_tail: string
}
