import React, { useState, useCallback, useEffect } from 'react'
import PropTypes from 'prop-types'
import { Field, Form } from 'react-final-form'
import { useDispatch } from 'react-redux'
import Button from '@material-ui/core/Button'
import Card from '@material-ui/core/Card'
import CardActions from '@material-ui/core/CardActions'
import CircularProgress from '@material-ui/core/CircularProgress'
import Link from '@material-ui/core/Link'
import TextField from '@material-ui/core/TextField'
import { ThemeProvider, makeStyles } from '@material-ui/core/styles'
import {
  createMuiTheme,
  useLocale,
  useLogin,
  useNotify,
  useSetLocale,
  useTranslate,
} from 'react-admin'

import Notification from './Notification'
import useCurrentTheme from '../themes/useCurrentTheme'
import config from '../config'
import { clearQueue } from '../actions'
import LanguageToggle from './LanguageToggle'
import { INSIGHTS_DOC_URL } from '../consts.js'

const useStyles = makeStyles((theme) => ({
  main: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: '100vh',
    '@supports (min-height: 100svh)': { minHeight: '100svh' },
    boxSizing: 'border-box',
    padding: 'clamp(16px, 4vw, 64px)',
    background:
      'radial-gradient(ellipse at 14% 26%, #143649, transparent 58%), radial-gradient(ellipse at 92% 86%, #0f303c, transparent 56%), #06121f',
  },
  card: {
    width: '100%',
    maxWidth: 990,
    minHeight: 540,
    position: 'relative',
    display: 'flex',
    flexDirection: 'column',
    justifyContent: 'center',
    padding: '58px clamp(42px, 5vw, 72px)',
    paddingLeft: 'calc(52% + 48px)',
    boxSizing: 'border-box',
    borderRadius: 26,
    border: '1px solid rgba(165,217,232,.15)',
    boxShadow: '0 26px 100px rgba(0,8,18,.46)',
    overflow: 'hidden',
    '&::before': {
      content: '""',
      position: 'absolute',
      left: 0,
      top: 0,
      bottom: 0,
      width: '52%',
      background: 'url("./sunrain.svg") center / cover no-repeat #15364a',
    },
    '@media(min-width:1076px)': { paddingLeft: 576 },
    '@media(max-width:820px)': {
      maxWidth: 440,
      minHeight: 0,
      borderRadius: 20,
      padding:
        'calc(clamp(114px, 23vh, 175px) + 26px) clamp(20px, 6vw, 36px) 26px',
      '&::before': {
        width: '100%',
        height: 'clamp(114px, 23vh, 175px)',
        backgroundPosition: 'center 48%',
      },
    },
  },
  avatar: { display: 'flex', alignItems: 'center', gap: 12, marginBottom: 28 },
  icon: { width: 54, height: 54, borderRadius: 15 },
  systemName: {
    margin: 0,
    fontWeight: 700,
    letterSpacing: '-.035em',
    fontSize: 'clamp(24px, 3vw, 30px)',
    lineHeight: 1.25,
  },
  form: { display: 'grid', gap: 20 },
  input: { minWidth: 0 },
  welcome: {
    color: theme.palette.text.secondary,
    fontSize: 14,
    marginBottom: 16,
    overflowWrap: 'anywhere',
  },
  actions: { padding: '25px 0 0' },
  requestAccount: {
    display: 'block',
    textAlign: 'center',
    marginTop: 14,
    padding: '6px 0',
    fontWeight: 600,
  },
  button: {
    minHeight: 48,
    borderRadius: 12,
    fontSize: 16,
    fontWeight: 650,
    gap: 10,
    boxShadow: 'none',
  },
  systemNameLink: {
    textDecoration: 'none',
    color: 'inherit',
    '&:hover': { textDecoration: 'underline' },
  },
  message: {
    marginTop: 25,
    textAlign: 'center',
    color: theme.palette.text.secondary,
    wordBreak: 'break-word',
    fontSize: 12,
    lineHeight: 1.65,
  },
}))

function Brand() {
  const translate = useTranslate()
  const name = translate('sunrain.appName')
  useEffect(() => {
    document.title = name
  }, [name])
  const classes = useStyles()
  return (
    <div className={classes.avatar}>
      <LanguageToggle login />
      <img src="./sunrise.svg" className={classes.icon} alt="" />
      <h1 className={classes.systemName}>{name}</h1>
    </div>
  )
}

const renderInput = ({
  meta: { touched, error } = {},
  input: { ...inputProps },
  ...props
}) => (
  <TextField
    variant="outlined"
    id={'sunrain-' + inputProps.name}
    autoComplete={
      inputProps.name === 'username'
        ? 'username'
        : config.firstTime
          ? 'new-password'
          : 'current-password'
    }
    error={!!(touched && error)}
    helperText={touched && error}
    {...inputProps}
    {...props}
    fullWidth
  />
)

const FormLogin = ({ loading, handleSubmit, validate }) => {
  const translate = useTranslate()
  const locale = useLocale()
  const classes = useStyles()

  return (
    <Form
      onSubmit={handleSubmit}
      validate={validate}
      render={({ handleSubmit }) => (
        <form onSubmit={handleSubmit} noValidate>
          <div className={classes.main}>
            <Card className={classes.card}>
              <Brand />
              {config.welcomeMessage && (
                <div
                  className={classes.welcome}
                  dangerouslySetInnerHTML={{ __html: config.welcomeMessage }}
                />
              )}
              <div className={classes.form}>
                <div className={classes.input}>
                  <Field
                    autoFocus
                    name="username"
                    component={renderInput}
                    label={translate('ra.auth.username')}
                    disabled={loading}
                    spellCheck={false}
                  />
                </div>
                <div className={classes.input}>
                  <Field
                    name="password"
                    component={renderInput}
                    label={translate('ra.auth.password')}
                    type="password"
                    disabled={loading}
                  />
                </div>
              </div>
              <CardActions className={classes.actions}>
                <Button
                  variant="contained"
                  type="submit"
                  color="primary"
                  disabled={loading}
                  className={classes.button}
                  fullWidth
                >
                  {loading && <CircularProgress size={25} thickness={2} />}
                  {translate('ra.auth.sign_in')}
                </Button>
              </CardActions>
              <Link
                className={classes.requestAccount}
                href="./listen.html#register"
              >
                {locale.startsWith('zh') ? '申请账号' : 'Request an account'}
              </Link>
              <div className={classes.message}>
                Powered by{' '}
                <a
                  href="https://www.navidrome.org"
                  target="_blank"
                  rel="noopener noreferrer"
                  className={classes.systemNameLink}
                >
                  Navidrome
                </a>
              </div>
            </Card>
            <Notification />
          </div>
        </form>
      )}
    />
  )
}

const InsightsNotice = ({ url }) => {
  const translate = useTranslate()
  const classes = useStyles()

  const anchorRegex = /\[(.+?)]/g
  const originalMsg = translate('ra.auth.insightsCollectionNote')

  // Split the entire message on newlines
  const lines = originalMsg.split('\n')

  const renderedLines = lines.map((line, lineIndex) => {
    const segments = []
    let lastIndex = 0
    let match

    // Find bracketed text in each line
    while ((match = anchorRegex.exec(line)) !== null) {
      // match.index is where "[something]" starts
      // match[1] is the text inside the brackets
      const bracketText = match[1]

      // Push the text before the bracket
      segments.push(line.slice(lastIndex, match.index))

      // Push the <Link> component
      segments.push(
        <Link
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          key={`${lineIndex}-${match.index}`}
          style={{ cursor: 'pointer' }}
        >
          {bracketText}
        </Link>,
      )

      // Update lastIndex to the character right after the bracketed text
      lastIndex = match.index + match[0].length
    }

    // Push the remaining text after the last bracket
    segments.push(line.slice(lastIndex))

    // Return this line’s parts, plus a <br/> if not the last line
    return (
      <React.Fragment key={lineIndex}>
        {segments}
        {lineIndex < lines.length - 1 && <br />}
      </React.Fragment>
    )
  })

  return <div className={classes.message}>{renderedLines}</div>
}

const FormSignUp = ({ loading, handleSubmit, validate }) => {
  const translate = useTranslate()
  const classes = useStyles()

  return (
    <Form
      onSubmit={handleSubmit}
      validate={validate}
      render={({ handleSubmit }) => (
        <form onSubmit={handleSubmit} noValidate>
          <div className={classes.main}>
            <Card className={classes.card}>
              <Brand />
              <div className={classes.welcome}>
                {translate('ra.auth.welcome1').replace(
                  'Navidrome',
                  translate('sunrain.appName'),
                )}
              </div>
              <div className={classes.welcome}>
                {translate('ra.auth.welcome2')}
              </div>
              <div className={classes.form}>
                <div className={classes.input}>
                  <Field
                    autoFocus
                    name="username"
                    component={renderInput}
                    label={translate('ra.auth.username')}
                    disabled={loading}
                    spellCheck={false}
                  />
                </div>
                <div className={classes.input}>
                  <Field
                    name="password"
                    component={renderInput}
                    label={translate('ra.auth.password')}
                    type="password"
                    disabled={loading}
                  />
                </div>
                <div className={classes.input}>
                  <Field
                    name="confirmPassword"
                    component={renderInput}
                    label={translate('ra.auth.confirmPassword')}
                    type="password"
                    disabled={loading}
                  />
                </div>
              </div>
              <CardActions className={classes.actions}>
                <Button
                  variant="contained"
                  type="submit"
                  color="primary"
                  disabled={loading}
                  className={classes.button}
                  fullWidth
                >
                  {loading && <CircularProgress size={25} thickness={2} />}
                  {translate('ra.auth.buttonCreateAdmin')}
                </Button>
              </CardActions>
              <InsightsNotice url={INSIGHTS_DOC_URL} />
            </Card>
            <Notification />
          </div>
        </form>
      )}
    />
  )
}

const Login = ({ location }) => {
  const [loading, setLoading] = useState(false)
  const translate = useTranslate()
  const notify = useNotify()
  const login = useLogin()
  const dispatch = useDispatch()

  const handleSubmit = useCallback(
    (auth) => {
      setLoading(true)
      dispatch(clearQueue())
      login(auth, location.state ? location.state.nextPathname : '/').catch(
        (error) => {
          setLoading(false)
          notify(
            typeof error === 'string'
              ? error
              : typeof error === 'undefined' || !error.message
                ? 'ra.auth.sign_in_error'
                : error.message,
            'warning',
          )
        },
      )
    },
    [dispatch, login, notify, setLoading, location],
  )

  const validateLogin = useCallback(
    (values) => {
      const errors = {}
      if (!values.username) {
        errors.username = translate('ra.validation.required')
      }
      if (!values.password) {
        errors.password = translate('ra.validation.required')
      }
      return errors
    },
    [translate],
  )

  const validateSignup = useCallback(
    (values) => {
      const errors = validateLogin(values)
      const regex = /^\w+$/g
      if (values.username && !values.username.match(regex)) {
        errors.username = translate('ra.validation.invalidChars')
      }
      if (!values.confirmPassword) {
        errors.confirmPassword = translate('ra.validation.required')
      }
      if (values.confirmPassword !== values.password) {
        errors.confirmPassword = translate('ra.validation.passwordDoesNotMatch')
      }
      return errors
    },
    [translate, validateLogin],
  )

  if (config.firstTime) {
    return (
      <FormSignUp
        handleSubmit={handleSubmit}
        validate={validateSignup}
        loading={loading}
      />
    )
  }
  return (
    <FormLogin
      handleSubmit={handleSubmit}
      validate={validateLogin}
      loading={loading}
    />
  )
}

Login.propTypes = {
  authProvider: PropTypes.func,
  previousRoute: PropTypes.string,
}

// We need to put the ThemeProvider decoration in another component
// Because otherwise the useStyles() hook used in Login won't get
// the right theme
const LoginWithTheme = (props) => {
  const theme = useCurrentTheme()
  const setLocale = useSetLocale()

  useEffect(() => {
    if (
      !['en', 'zh-Hans'].includes(config.defaultLanguage) &&
      !localStorage.getItem('locale')
    ) {
      setLocale(config.defaultLanguage)
    }
  }, [setLocale])

  return (
    <ThemeProvider theme={createMuiTheme(theme)}>
      <Login {...props} />
    </ThemeProvider>
  )
}

export default LoginWithTheme
