import { vi } from 'vitest'
import type { EntityInfo, EntitySchema, OperationReport, Row, RowsPage, SignInOptions } from '../lib/types'

// Test fixtures stand in for the API. They live under src/test/, which the
// "no hard-coded option lists" check in backend/tests/test_api.py skips.

export interface Call {
  method: string
  path: string
  query: URLSearchParams
  body: unknown
}

type Handler = (call: Call) => { status?: number; body: unknown } | undefined

export const ENTITIES: EntityInfo[] = [
  { name: 'students', label: 'Students', kind: 'table', group: 'Data', can_write: true, has_summary: true, can_promote: true },
  { name: 'faculty', label: 'Faculty & admins', kind: 'table', group: 'Data', can_write: true, has_summary: false, can_promote: false },
  { name: 'year_summary_view', label: 'Year summary', kind: 'view', group: 'Views (read-only)', can_write: false, has_summary: false, can_promote: false },
]

const column = (name: string, label: string, extra: Partial<EntitySchema['columns'][number]> = {}) => ({
  name, label, data_type: 'varchar', column_type: 'varchar(100)', input: 'text' as const, nullable: false,
  default: null, primary_key: false, auto: false, readonly: false, required: true, max_length: 100,
  enum_values: [], fk: null, note: null, write_only: false, ...extra,
})

export const STUDENT_SCHEMA: EntitySchema = {
  entity: 'students', label: 'Students', table: 'student', kind: 'table', primary_key: ['student_id'],
  columns: [
    column('student_id', 'Student id', { input: 'integer', primary_key: true, auto: true, readonly: true, required: false }),
    column('student_name', 'Student name'),
    column('year_id', 'Year', { input: 'fk', fk: { entity: 'academic_years', label: 'Academic years', option_count: 4 } }),
    column('email', 'Email'),
    column('password', 'Password', { input: 'password', write_only: true }),
  ],
  filters: [{ column: 'year_id', label: 'Year', kind: 'fk' }],
  default_sort: 'student_id', search_columns: ['student_name', 'email'], choice_rules: null, page_sizes: [10, 25, 50],
  deletes_with: ['Attempts', 'Answers', 'Results'], sql_file: 'students.sql',
}

export const FACULTY_SCHEMA: EntitySchema = {
  ...STUDENT_SCHEMA, entity: 'faculty', label: 'Faculty & admins', table: 'faculty_admin',
  primary_key: ['faculty_admin_id'],
  columns: [
    column('faculty_admin_id', 'Faculty admin id', { input: 'integer', primary_key: true, auto: true, readonly: true }),
    column('faculty_name', 'Faculty name'),
    column('role', 'Role', { input: 'enum', enum_values: ['FACULTY', 'ADMIN'] }),
  ],
  filters: [{ column: 'role', label: 'Role', kind: 'enum' }],
}

export const YEARS = [
  { value: 1, label: 'FE - First Year' }, { value: 2, label: 'SE - Second Year' },
  { value: 3, label: 'TE - Third Year' }, { value: 4, label: 'BE - Final Year' },
]

export const STUDENTS: Row[] = [
  { _id: '1', student_id: 1, student_name: 'Aarav Shah', year_id: 2, email: 'aarav@x.edu', _labels: { year_id: 'SE - Second Year' } },
  { _id: '2', student_id: 2, student_name: 'Diya Patel', year_id: 2, email: 'diya@x.edu', _labels: { year_id: 'SE - Second Year' } },
  { _id: '3', student_id: 3, student_name: 'Vihaan Mehta', year_id: 3, email: 'vihaan@x.edu', _labels: { year_id: 'TE - Third Year' } },
]

export function page(rows: Row[], entity = 'students'): RowsPage {
  return { entity, rows, total: rows.length, page: 1, page_size: 25, sort: 'student_id', direction: 'asc',
    sql: 'SELECT ... FROM `student`', params: {} }
}

export function report(action: OperationReport['action'], ids: string[]): OperationReport {
  return { entity: 'students', action, affected_rows: ids.length, changed_ids: ids,
    statements: [{ sql: 'DELETE FROM `student` WHERE `student_id` = :k_student_id', params: { k_student_id: 1 }, rows: 1 }],
    stored_rows: [], audit_rows: [{ table: 'student_audit', action: 'DELETE' }], audit_total: 1, trigger_effects: [] }
}

export const SIGN_IN_OPTIONS: SignInOptions = {
  demo_accounts: [{ username: 'admin', label: 'Neha Kulkarni', password: 'Password@123' }],
}

export const ADMIN_USER = { id: 1, role: 'ADMIN', name: 'Neha Kulkarni', username: 'admin', email: 'admin@oems.edu' }

export const STUDENTS_FILE = {
  entity: 'students', file: 'students.sql', path: '/oems/database/students.sql', updated_at: '2026-10-25 19:00:00',
  content: "INSERT INTO student (student_id, student_name) VALUES\n (1, 'Aarav Shah'),\n (2, 'Diya Patel');\n",
  log_file: 'dml_log.sql', log_tail: "-- 2026-10-25 19:00:00  delete on students\nDELETE FROM `student` WHERE `student_id` = 7;",
}

const defaults: Handler = ({ method, path, query }) => {
  if (method !== 'GET') return undefined
  if (path === '/api/auth/options') return { body: SIGN_IN_OPTIONS }
  if (path === '/api/sql-files/students') return { body: STUDENTS_FILE }
  if (path === '/api/entities') return { body: ENTITIES }
  if (path === '/api/entities/students/schema') return { body: STUDENT_SCHEMA }
  if (path === '/api/entities/faculty/schema') return { body: FACULTY_SCHEMA }
  if (path === '/api/entities/students/rows') {
    const year = query.get('f.year_id')
    return { body: page(year ? STUDENTS.filter((s) => String(s.year_id) === year) : STUDENTS) }
  }
  if (path === '/api/entities/faculty/rows') return { body: page([], 'faculty') }
  if (path === '/api/entities/students/summary') return { body: null }
  if (path === '/api/entities/academic_years/options') return { body: { items: YEARS, total: YEARS.length } }
  if (path === '/api/recent-changes') return { body: [] }
  return undefined
}

/** Replaces fetch with a router over `handlers` (checked first) and the defaults above. */
export function installApi(...handlers: Handler[]) {
  const calls: Call[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const call: Call = {
      method: init?.method ?? 'GET', path: url.pathname, query: url.searchParams,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    }
    calls.push(call)
    const hit = [...handlers, defaults].map((h) => h(call)).find(Boolean)
    if (!hit) return new Response(JSON.stringify({ error: { code: 'not_found', message: `no fake for ${call.path}` } }),
      { status: 404 })
    return new Response(JSON.stringify(hit.body), { status: hit.status ?? 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return calls
}

export function signIn(role = ADMIN_USER.role) {
  sessionStorage.setItem('oems.token', 'test-token')
  sessionStorage.setItem('oems.user', JSON.stringify({ id: 1, role, name: 'Test User', username: 'test',
    email: 't@x.edu' }))
}
