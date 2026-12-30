import stylesheet from './sunrain.css.js'

const night = '#091725'
const surface = '#112638'
const mint = '#72e4cf'
const amber = '#ffbd6b'
const text = '#eff8fc'
const soft = '#a8bece'
const line = 'rgba(177,215,237,0.14)'
const tint = 'rgba(114,228,207,.09)'
const shadow = '0 15px 48px rgba(3,12,23,.28)'

export default {
  themeName: 'Sunrain Dark',
  browserColor: night,
  palette: {
    type: 'dark',
    primary: {
      main: mint,
      light: '#a4f4e5',
      dark: '#52c8b8',
      contrastText: night,
    },
    secondary: {
      main: amber,
      light: '#ffda99',
      dark: '#d79148',
      contrastText: night,
    },
    background: { default: night, paper: surface },
    text: { primary: text, secondary: soft, disabled: '#8396a8' },
    divider: line,
    action: {
      active: soft,
      hover: 'rgba(141, 204, 219, .075)',
      selected: tint,
      disabled: '#8095a7',
      disabledBackground: 'rgba(170, 200, 220, .13)',
    },
    success: { main: mint },
    warning: { main: amber },
    info: { main: '#83cafe' },
    error: { main: '#ff9186' },
  },
  typography: {
    fontFamily:
      '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
    button: { textTransform: 'none', fontWeight: 600, letterSpacing: '.01em' },
    h5: { fontWeight: 700, letterSpacing: '-.015em' },
    h6: { fontWeight: 650, fontSize: '1.13rem' },
    subtitle2: { fontWeight: 600 },
  },
  shape: { borderRadius: 12 },
  overrides: {
    MuiCssBaseline: {
      '@global': {
        body: { scrollbarColor: '#37556a ' + night },
        '::selection': { background: '#2b716f', color: 'white' },
      },
    },
    MuiAppBar: {
      colorSecondary: {
        color: text,
        backgroundColor: '#0c1e2d',
        boxShadow: 'inset 0 -1px ' + line,
      },
    },
    MuiPaper: {
      rounded: { borderRadius: 15 },
      elevation1: { boxShadow: '0 0 0 1px ' + line },
      elevation8: { boxShadow: shadow },
      elevation24: { boxShadow: shadow },
    },
    MuiDialog: {
      paper: {
        border: '1px solid ' + line,
        '@media(max-width: 599px)': { margin: 12 },
      },
      paperFullWidth: {
        '@media(max-width:599px)': { width: 'calc(100% - 24px)' },
      },
    },
    MuiDialogTitle: { root: { padding: '20px 24px' } },
    MuiButton: {
      root: { borderRadius: 10 },
      contained: { boxShadow: 'none', '&:hover': { boxShadow: 'none' } },
      outlinedPrimary: { borderColor: 'rgba(114,228,207,.36)' },
    },
    MuiOutlinedInput: {
      root: { background: 'rgba(3,13,25,.18)', borderRadius: 10 },
      notchedOutline: { borderColor: 'rgba(168,198,218,.24)' },
    },
    MuiFilledInput: {
      root: {
        borderRadius: '10px 10px 0 0',
        backgroundColor: 'rgba(145,192,220,.06)',
      },
    },
    MuiTableCell: {
      root: { borderBottom: '1px solid ' + line },
      head: { fontWeight: 600, color: soft, backgroundColor: '#132d40' },
    },
    MuiTableRow: {
      root: {
        '&.Mui-selected, &.Mui-selected:hover': { backgroundColor: tint },
      },
    },
    MuiChip: {
      root: { fontWeight: 500 },
      outlined: { borderColor: 'rgba(168,198,218,.22)' },
    },
    MuiMenuItem: { root: { fontSize: '.92rem' } },
    MuiListItemIcon: { root: { color: '#8aaabd' } },
    MuiLinearProgress: {
      root: { borderRadius: 4 },
      colorPrimary: { backgroundColor: '#234353' },
    },
    RaLayout: {
      root: { color: text, minWidth: 0 },
      content: {
        minWidth: 0,
        background:
          'radial-gradient(ellipse 1150px 440px at 18% 0%, #0f2a3a, transparent), ' +
          night,
        '@media(min-width:960px)': { padding: '16px 28px 32px' },
      },
    },
    RaAppBar: {
      toolbar: {
        paddingRight: 12,
        '@media(max-width:599px)': { paddingRight: 2 },
      },
    },
    RaSidebar: {
      fixed: {
        background: '#0c1e2d',
        boxShadow: 'inset -1px 0 ' + line,
        overflowY: 'auto',
      },
    },
    RaListToolbar: { toolbar: { gap: 6 } },
    RaDatagrid: { headerCell: { backgroundColor: '#132d40' } },
    RaList: {
      content: {
        border: '1px solid ' + line,
        borderRadius: 16,
        boxShadow: 'none',
        backgroundColor: '#0e2131',
      },
    },
    NDAlbumGridView: {
      root: { '@media(max-width:599px)': { margin: 14 } },
      albumName: { marginTop: 10, color: text, fontWeight: 600 },
      albumSubtitle: { color: soft, display: 'block', marginTop: 3 },
      albumVersion: { color: soft },
      link: {
        borderRadius: 12,
        overflow: 'hidden',
        lineHeight: 0,
        backgroundColor: night,
        boxShadow: '0 5px 15px rgba(1,8,16,.25)',
      },
      tileBar: { marginBottom: 0 },
      tileBarMobile: { marginBottom: 0 },
      albumContainer: { '&:hover $albumName': { color: mint } },
      albumPlayButton: {
        backgroundColor: mint,
        color: night,
        '&:hover': { backgroundColor: '#a4f4e5' },
      },
    },
    NDAlbumDetails: {
      root: { background: 'linear-gradient(110deg,#18384b, #102535)' },
      recordName: { fontWeight: 700 },
    },
    NDPlaylistDetails: {
      container: { background: 'linear-gradient(110deg,#18384b, #102535)' },
    },
    NDMobileArtistDetails: {
      bgContainer: {
        background:
          'linear-gradient(to bottom,rgba(9,23,37,.6),#091725) !important',
      },
    },
    NDAudioPlayer: {
      audioTitle: { color: text, fontSize: 14 },
      songTitle: { fontWeight: 600 },
      songInfo: { color: soft, fontSize: 12 },
      songAlbum: { fontStyle: 'normal' },
    },
    SunrainMenu: {
      root: {
        '& .MuiMenuItem-root': {
          borderRadius: 10,
          minHeight: 40,
          margin: '2px 8px',
          fontWeight: 500,
          fontSize: 14,
        },
        '& .MuiListItemIcon-root': { minWidth: 36 },
        '& .MuiDivider-root': { margin: '14px 18px' },
      },
      closed: { '& .MuiMenuItem-root': { paddingLeft: 8, paddingRight: 8 } },
      active: {
        '&&, &&:hover': {
          backgroundColor: 'rgba(114,228,207,.12)',
          color: mint,
          fontWeight: 650,
        },
        '& .MuiListItemIcon-root': { color: mint },
      },
    },
    SunrainStudio: {
      dedup: {
        border: '1px solid rgba(114,228,207,.16)',
        background:
          'linear-gradient(108deg,rgba(43,129,125,.2),rgba(17,38,56,.72))',
        padding: '16px 20px',
      },
      counts: { '& strong': { color: amber, fontSize: 17 } },
      row: {
        '&:hover': { backgroundColor: tint },
        '&.Mui-disabled': { opacity: 0.66 },
      },
      icon: { backgroundColor: tint },
      toolbar: { background: '#0e2334', borderRadius: 12 },
    },
    SunrainBatch: {
      card: {
        background: 'linear-gradient(120deg, #132e41 0%, #102535 76%)',
        boxShadow: shadow,
      },
      report: { backgroundColor: 'rgba(4,14,25,.36)' },
      stats: { '& strong': { color: amber } },
    },
  },
  player: { theme: 'dark', stylesheet },
}
