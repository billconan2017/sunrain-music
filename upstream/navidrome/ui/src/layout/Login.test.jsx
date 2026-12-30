import { TranslationProvider } from 'ra-core'
import provider from '../i18n/provider'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Provider } from 'react-redux'
import { createStore } from 'redux'
import { useLogin } from 'react-admin'
import Login from './Login'
import config from '../config'
import { themeReducer } from '../reducers/themeReducer'

vi.mock('react-admin', async () => {
  const { createTheme } = await import('@material-ui/core/styles')
  const { useLocale, useSetLocale, useTranslate } = await import('ra-core')
  return {
    createMuiTheme: createTheme,
    useLogin: vi.fn(),
    useNotify: () => vi.fn(),
    useLocale,
    useSetLocale,
    useTranslate,
  }
})
vi.mock('./Notification', () => ({ default: () => null }))
vi.mock('../dataProvider', () => ({ default: {} }))

function renderLogin() {
  const theme = themeReducer(undefined, {})
  const store = createStore((state = { theme }) => state)
  render(
    <Provider store={store}>
      <TranslationProvider i18nProvider={provider}>
        <Login location={{ state: { nextPathname: '/studio' } }} />
      </TranslationProvider>
    </Provider>,
  )
}

beforeEach(() => {
  config.firstTime = false
  vi.resetAllMocks()
})

it('uses the Sunrain mark and preserves the login destination and native password manager fields', async () => {
  const login = vi.fn().mockResolvedValue(undefined)
  useLogin.mockReturnValue(login)
  renderLogin()
  expect(screen.getByRole('heading')).toHaveTextContent('Sunrain 音乐')
  expect(document.querySelector('img')).toHaveAttribute('src', './sunrise.svg')
  const username = screen.getByLabelText('用户名')
  const password = screen.getByLabelText('密码')
  expect(username).toHaveAttribute('autocomplete', 'username')
  expect(password).toHaveAttribute('autocomplete', 'current-password')
  fireEvent.change(username, { target: { value: 'listener' } })
  fireEvent.change(password, { target: { value: 'test' } })
  fireEvent.click(screen.getByRole('button', { name: '登录' }))
  await waitFor(() =>
    expect(login).toHaveBeenCalledWith(
      { username: 'listener', password: 'test' },
      '/studio',
    ),
  )
})

it('keeps first-login account validation on the branded screen', () => {
  const login = vi.fn()
  useLogin.mockReturnValue(login)
  config.firstTime = true
  renderLogin()
  expect(screen.getByLabelText('确认密码')).toHaveAttribute(
    'autocomplete',
    'new-password',
  )
  fireEvent.click(screen.getByRole('button', { name: '创建管理员' }))
  expect(login).not.toHaveBeenCalled()
  config.firstTime = false
})

it('switches sign-in languages locally without submitting or clearing typed values', async () => {
  const login = vi.fn()
  useLogin.mockReturnValue(login)
  renderLogin()
  fireEvent.change(screen.getByLabelText('用户名'), {
    target: { value: 'listener' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'English' }))
  expect(await screen.findByLabelText('Username')).toHaveValue('listener')
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled()
  expect(screen.getByRole('heading')).toHaveTextContent('Sunrain Music')
  expect(localStorage.getItem('locale')).toBe('en')
  expect(document.documentElement.lang).toBe('en')
  fireEvent.click(screen.getByRole('button', { name: '简体中文' }))
  expect(await screen.findByLabelText('用户名')).toHaveValue('listener')
  expect(localStorage.getItem('locale')).toBe('zh-Hans')
  expect(login).not.toHaveBeenCalled()
})
