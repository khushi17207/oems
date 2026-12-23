import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ToastProvider } from '../components/ui'
import { AuthProvider } from '../lib/auth'
import { ADMIN_USER, ENTITIES, installApi, report, signIn, STUDENTS, STUDENTS_FILE } from './fakeApi'

function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

const rowCheckbox = (id: string) => screen.getByLabelText(`Select row ${id}`)

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('sign-in', () => {
  it('shows the administrator sign-in with the demo account from the API', async () => {
    installApi()
    renderApp()
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByRole('radiogroup', { name: 'Account type' })).not.toBeInTheDocument()
    expect(screen.queryByText(/create an account/i)).not.toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: 'Neha Kulkarni · admin' }))
    expect(screen.getByLabelText('Username or e-mail')).toHaveValue('admin')
    expect(screen.getByLabelText('Password')).toHaveValue('Password@123')
  })

  it('signs in and opens the dashboard', async () => {
    const calls = installApi(({ method, path }) => (method === 'POST' && path === '/api/auth/login'
      ? { body: { access_token: 't', user: ADMIN_USER } } : undefined))
    renderApp()
    await userEvent.click(await screen.findByRole('button', { name: 'Neha Kulkarni · admin' }))
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('combobox', { name: 'Manage' })).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/api/auth/login')?.body).toEqual(
      { username: 'admin', password: 'Password@123' })
  })

  it('shows why a non-administrator cannot sign in', async () => {
    installApi(({ method }) => (method === 'POST' ? { status: 403, body: { error: { code: 'admin_only',
      message: 'Only administrators can sign in to the dashboard.' } } } : undefined))
    renderApp()
    await userEvent.type(screen.getByLabelText('Username or e-mail'), 'rdeshpande')
    await userEvent.type(screen.getByLabelText('Password'), 'Password@123')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Only administrators')
  })
})

describe('dashboard', () => {
  it('fills the Manage dropdown and the Year filter from the API', async () => {
    installApi()
    signIn()
    renderApp()
    const manage = await screen.findByRole('combobox', { name: 'Manage' })
    await waitFor(() => expect(within(manage).getAllByRole('option')).toHaveLength(ENTITIES.length))
    expect(within(manage).getByRole('group', { name: 'Views (read-only)' })).toBeInTheDocument()
    const year = await screen.findByRole('combobox', { name: 'Year' })
    await waitFor(() => expect(within(year).getByRole('option', { name: 'SE - Second Year' })).toBeInTheDocument())
    expect(await screen.findByText('Aarav Shah')).toBeInTheDocument()
  })

  it('sends the chosen year as a filter and shows only those rows', async () => {
    const calls = installApi()
    signIn()
    renderApp()
    const year = await screen.findByRole('combobox', { name: 'Year' })
    await screen.findByRole('option', { name: 'TE - Third Year' })
    await userEvent.selectOptions(year, '3')
    await waitFor(() => expect(screen.queryByText('Aarav Shah')).not.toBeInTheDocument())
    expect(screen.getByText('Vihaan Mehta')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/entities/students/rows' && c.query.get('f.year_id') === '3')).toBe(true)
  })

  it('renders ENUM filters as radio buttons built from the schema', async () => {
    installApi()
    signIn()
    renderApp('/?entity=faculty')
    const group = await screen.findByRole('radiogroup')
    expect(within(group).getAllByRole('radio').map((r) => r.getAttribute('value'))).toEqual(['', 'FACULTY', 'ADMIN'])
  })

  it('tracks checkbox selection and deletes the ticked rows in one request', async () => {
    const calls = installApi(({ method, path }) =>
      method === 'DELETE' && path === '/api/entities/students/rows' ? { body: report('delete', ['1', '2']) } : undefined)
    signIn()
    renderApp()
    await screen.findByText('Aarav Shah')
    const deleteButton = screen.getByRole('button', { name: /Delete selected \(0\)/ })
    expect(deleteButton).toBeDisabled()

    await userEvent.click(rowCheckbox('1'))
    expect(screen.getByRole('button', { name: 'Edit selected' })).toBeEnabled()
    await userEvent.click(rowCheckbox('2'))
    expect(screen.getByRole('button', { name: 'Edit selected' })).toBeDisabled()     // exactly one row needed
    expect(screen.getByLabelText('Select all rows on this page')).toHaveProperty('indeterminate', true)

    await userEvent.click(screen.getByRole('button', { name: /Delete selected \(2\)/ }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText('#1 · Aarav Shah')).toBeInTheDocument()
    expect(dialog).toHaveTextContent('Attempts, Answers, Results are deleted with them')
    expect(within(dialog).getByText('#2 · Diya Patel')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete 2' }))

    await screen.findByText('Deleted 2 rows in students.')
    const del = calls.find((c) => c.method === 'DELETE')
    expect(del?.body).toEqual({ ids: ['1', '2'] })
    expect(screen.getByText('SQL executed')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Delete selected \(0\)/ })).toBeDisabled()
  })

  it('select-all ticks every row on the page', async () => {
    installApi()
    signIn()
    renderApp()
    await screen.findByText('Aarav Shah')
    await userEvent.click(screen.getByLabelText('Select all rows on this page'))
    expect(screen.getByRole('button', { name: `Delete selected (${STUDENTS.length})` })).toBeEnabled()
  })

  it('shows the MySQL error in a banner and keeps the table unchanged', async () => {
    installApi(({ method }) => (method === 'DELETE' ? {
      status: 409,
      body: { error: { code: 'row_referenced', message: 'Row 1 could not be deleted, so no rows were deleted (rolled back).',
        details: { mysql_errno: 1451, failed_id: '1' } } },
    } : undefined))
    signIn()
    renderApp()
    await screen.findByText('Aarav Shah')
    await userEvent.click(rowCheckbox('1'))
    await userEvent.click(screen.getByRole('button', { name: /Delete selected \(1\)/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete 1' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('rolled back')
    expect(alert).toHaveTextContent('MySQL error 1451')
    expect(alert).toHaveTextContent('row 1')
    expect(screen.getByText('Aarav Shah')).toBeInTheDocument()
  })

  it('generates the insert form from the schema and posts only filled values', async () => {
    const calls = installApi(({ method }) => (method === 'POST' ? { status: 201, body: report('insert', ['9']) } : undefined))
    signIn()
    renderApp('/?entity=students&f.year_id=2')
    await screen.findByText('Aarav Shah')
    await userEvent.click(screen.getByRole('button', { name: 'Add new' }))
    const dialog = screen.getByRole('dialog')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert row' }))
    expect(within(dialog).getAllByText('Required.')).toHaveLength(3)     // name, email, password (year pre-filled)

    await userEvent.type(within(dialog).getByLabelText('Student name'), 'Meera Joshi')
    await userEvent.type(within(dialog).getByLabelText('Email'), 'meera@x.edu')
    await userEvent.type(within(dialog).getByLabelText('Password'), 'Secret2026x')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Insert row' }))
    await screen.findByText('Inserted 1 row in students.')
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      values: { student_name: 'Meera Joshi', year_id: 2, email: 'meera@x.edu', password: 'Secret2026x' },
    })
  })

  it('shows the SQL file kept in step with the table and loads it after confirmation', async () => {
    const calls = installApi(({ method, path }) => (method === 'POST' && path === '/api/sql-files/students/load'
      ? { body: { ...report('load', ['1']), affected_rows: 3 } } : undefined))
    signIn()
    renderApp()
    const panel = await screen.findByRole('region', { name: 'SQL file' })
    expect(await within(panel).findByText(/INSERT INTO student/)).toBeInTheDocument()
    expect(within(panel).getByText(STUDENTS_FILE.path)).toBeInTheDocument()
    expect(within(panel).getByText(/DELETE FROM `student`/)).toBeInTheDocument()    // statement log
    await userEvent.click(within(panel).getByRole('button', { name: 'Load file into database' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('rows that are in the table but not in the file are deleted')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Load file' }))
    await screen.findByText('Applied 3 rows in students.')
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/sql-files/students/load')).toBe(true)
  })
})
