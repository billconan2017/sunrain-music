import { Button, makeStyles } from '@material-ui/core'
import Translate from '@material-ui/icons/Translate'
import { useLocale, useSetLocale } from 'react-admin'

const useStyles = makeStyles((theme) => ({
  button: {
    flexShrink: 0,
    minWidth: 0,
    padding: '6px 10px',
    fontSize: 13,
    textTransform: 'none',
    lineHeight: 1.5,
    fontWeight: 600,
    '& .MuiButton-startIcon': { marginLeft: 0, marginRight: 6 },
  },
  header: {
    [theme.breakpoints.down('xs')]: {
      padding: '7px 8px',
      '& .MuiButton-startIcon, & $full': { display: 'none' },
      '& $short': { display: 'inline' },
    },
  },
  login: {
    position: 'absolute',
    top: 14,
    right: 16,
    zIndex: 1,
    color: theme.palette.text.secondary,
    '@media(max-width:820px)': {
      color: '#eff8fc',
      backgroundColor: 'rgba(9,23,37,.87)',
      '&:hover': { backgroundColor: '#091725' },
    },
  },
  full: {},
  short: { display: 'none' },
}))

export default function LanguageToggle({ login = false }) {
  const locale = useLocale()
  const setLocale = useSetLocale()
  const classes = useStyles()
  const toEnglish = locale.startsWith('zh')
  const label = toEnglish ? 'English' : '简体中文'
  return (
    <Button
      type="button"
      size="small"
      color="inherit"
      className={
        classes.button + ' ' + (login ? classes.login : classes.header)
      }
      aria-label={label}
      title={label}
      lang={toEnglish ? 'en' : 'zh-Hans'}
      startIcon={<Translate />}
      onClick={() => setLocale(toEnglish ? 'en' : 'zh-Hans')}
    >
      <span className={classes.full}>{label}</span>
      <span className={classes.short}>{toEnglish ? 'EN' : '中文'}</span>
    </Button>
  )
}
