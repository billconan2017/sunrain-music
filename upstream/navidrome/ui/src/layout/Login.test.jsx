import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Provider } from 'react-redux'
import { createStore } from 'redux'
import { useLogin } from 'react-admin'
import Login from './Login'
import config from '../config'
import { themeReducer } from '../reducers/themeReducer'

vi.mock('react-admin', async () => {
  const { createTheme } = await import('@material-ui/core/styles')
  return {
    createMuiTheme: createTheme,
    useLogin: vi.fn(),
    useNotify: () => vi.fn(),
    useRefresh: () => vi.fn(),
    useSetLocale: () => vi.fn(),
    useTranslate: () => (key) => key,
    useVersion: () => 0,
  }
})
vi.mock('./Notification', () => ({ default: () => null }))
vi.mock('../i18n', () => ({ retrieveTranslation: vi.fn() }))

function renderLogin() {
  localStorage.setItem('locale', 'zh-Hans')
  const theme = themeReducer(undefined, {})
  const store = createStore((state = { theme }) => state)
  render(
    <Provider store={store}>
      <Login location={{ state: { nextPathname: '/studio' } }} />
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
  const username = screen.getByLabelText('ra.auth.username')
  const password = screen.getByLabelText('ra.auth.password')
  expect(username).toHaveAttribute('autocomplete', 'username')
  expect(password).toHaveAttribute('autocomplete', 'current-password')
  fireEvent.change(username, { target: { value: 'listener' } })
  fireEvent.change(password, { target: { value: 'test' } })
  fireEvent.click(screen.getByRole('button'))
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
  expect(screen.getByLabelText('ra.auth.confirmPassword')).toHaveAttribute(
    'autocomplete',
    'new-password',
  )
  fireEvent.click(screen.getByRole('button'))
  expect(login).not.toHaveBeenCalled()
  config.firstTime = false
})
