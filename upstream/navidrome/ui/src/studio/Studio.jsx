import { useCallback, useEffect, useMemo, useState } from 'react'
import { Title, usePermissions } from 'react-admin'
import {
  Button,
  Chip,
  InputAdornment,
  LinearProgress,
  List,
  ListItem,
  makeStyles,
  Paper,
  TextField,
  Typography,
} from '@material-ui/core'
import { Alert, Pagination } from '@material-ui/lab'
import CheckCircleOutline from '@material-ui/icons/CheckCircleOutline'
import MusicNote from '@material-ui/icons/MusicNote'
import Refresh from '@material-ui/icons/Refresh'
import Search from '@material-ui/icons/Search'
import { formatDuration, formatNumber } from '../utils/formatters'
import { filters, loadTracks, missing, searchTracks } from './tracks'
import TrackEditor from './TrackEditor'
import BatchPanel from './BatchPanel'

const pageSize = 20
const useStyles = makeStyles(
  (theme) => ({
    page: {
      width: '100%',
      maxWidth: 1180,
      margin: '0 auto',
      padding: theme.spacing(3, 1, 4),
      boxSizing: 'border-box',
    },
    heading: {
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      marginBottom: theme.spacing(1),
    },
    dedup: {
      marginTop: theme.spacing(2),
      padding: theme.spacing(1.5, 2),
      backgroundColor: theme.palette.action.hover,
      borderRadius: theme.shape.borderRadius,
      fontVariantNumeric: 'tabular-nums',
    },
    counts: {
      display: 'flex',
      alignItems: 'baseline',
      flexWrap: 'wrap',
      gap: theme.spacing(0.5, 2.5),
      marginBottom: theme.spacing(0.5),
      [theme.breakpoints.down('xs')]: {
        display: 'grid',
        gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
        columnGap: theme.spacing(1),
      },
    },
    toolbar: {
      padding: theme.spacing(2),
      display: 'flex',
      flexWrap: 'wrap',
      alignItems: 'center',
      gap: theme.spacing(1.5),
      marginTop: theme.spacing(2),
    },
    search: { flex: '1 1 250px' },
    filters: { display: 'flex', gap: theme.spacing(1), flexWrap: 'wrap' },
    row: {
      display: 'grid',
      gridTemplateColumns: '38px minmax(0, 1fr) auto 56px 90px',
      gap: theme.spacing(2),
      borderTop: `1px solid ${theme.palette.divider}`,
      padding: theme.spacing(1.5, 2),
      [theme.breakpoints.down('sm')]: {
        gridTemplateColumns: 'minmax(0, 1fr) auto',
        gap: theme.spacing(0.5, 1),
        '& $details': { gridColumn: 1 },
        '& $action': { gridColumn: 2, gridRow: '1 / 3' },
        '& $icon, & $duration': { display: 'none' },
      },
    },
    icon: {
      width: 38,
      height: 38,
      display: 'grid',
      placeItems: 'center',
      background: theme.palette.action.hover,
      borderRadius: 8,
      color: theme.palette.primary.main,
    },
    details: { minWidth: 0 },
    duration: { textAlign: 'right', fontVariantNumeric: 'tabular-nums' },
    action: {
      display: 'flex',
      justifyContent: 'flex-end',
      alignItems: 'center',
      gap: 4,
      fontWeight: 500,
    },
    empty: { padding: theme.spacing(5, 2), textAlign: 'center' },
    footer: {
      display: 'flex',
      gap: theme.spacing(1),
      flexWrap: 'wrap',
      alignItems: 'center',
      justifyContent: 'space-between',
      borderTop: `1px solid ${theme.palette.divider}`,
      padding: theme.spacing(1.5, 2),
    },
  }),
  { name: 'SunrainStudio' },
)

function DedupSummary({ originals, duplicates, dedupPending }) {
  const styles = useStyles()
  if (originals == null) return null
  return (
    <div className={styles.dedup}>
      <Typography component="div" variant="body2" className={styles.counts}>
        <Typography variant="subtitle2" color="primary" component="span">
          全库自动去重
        </Typography>
        <span>
          原文件 <strong>{formatNumber(originals)}</strong>
        </span>
        <span>
          已合并 <strong>{formatNumber(duplicates)}</strong>
        </span>
        <span>
          声音比对中 <strong>{formatNumber(dedupPending)}</strong>
        </span>
      </Typography>
      <Typography component="p" variant="caption" color="textSecondary">
        同一录音只把优选版本列入播放和批量整理清单。音质较低的重复记录会合并，所有原文件均保留。
        {dedupPending > 0 && '稍后点「刷新列表」更新比对结果。'}
      </Typography>
    </div>
  )
}

const TrackRow = ({ track, onEdit }) => {
  const styles = useStyles()
  const gaps = Object.keys(missing).filter((key) => missing[key](track))
  const parts = track.path.split(/[\\/]/)
  const filename = parts.pop()
  return (
    <ListItem
      button
      className={styles.row}
      onClick={() => onEdit(track)}
      disabled={track.imported || !!track.readonly}
      title={track.path}
    >
      <span className={styles.icon}>
        <MusicNote />
      </span>
      <div className={styles.details}>
        <Typography noWrap>{track.title || filename}</Typography>
        <Typography variant="body2" color="textSecondary" noWrap>
          {[parts[0], track.artist || '未知歌手', track.album, track.year]
            .filter(Boolean)
            .join(' · ')}
        </Typography>
      </div>
      <Typography variant="caption" color="textSecondary">
        {!track.readonly && gaps.join(' · ')}
      </Typography>
      <Typography
        variant="body2"
        color="textSecondary"
        className={styles.duration}
      >
        {track.duration ? formatDuration(track.duration) : '—'}
      </Typography>
      <Typography variant="body2" color="primary" className={styles.action}>
        {track.readonly ? (
          '仅播放'
        ) : track.imported ? (
          <>
            <CheckCircleOutline fontSize="small" />
            已导入
          </>
        ) : (
          '编辑标签'
        )}
      </Typography>
    </ListItem>
  )
}

const TrackList = () => {
  const styles = useStyles()
  const [tracks, setTracks] = useState([])
  const [error, setError] = useState('')
  const [skipped, setSkipped] = useState(0)
  const [loading, setLoading] = useState(true)
  const [indexing, setIndexing] = useState(false)
  const [dedup, setDedup] = useState({})
  const refresh = useCallback(() => setLoading(true), [])
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('全部')
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState(null)

  useEffect(() => {
    if (!loading) return
    const controller = new AbortController()
    const { signal } = controller
    setError('')
    loadTracks(signal)
      .then((result) => {
        if (signal.aborted) return
        setTracks(result.tracks || [])
        const { originals, duplicates, dedupPending } = result
        setDedup({ originals, duplicates, dedupPending })
        setIndexing(result.indexing)
        setSkipped(result.errors)
      })
      .catch((err) => {
        if (!signal.aborted) setError(err.message)
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [loading])

  const matches = useMemo(() => searchTracks(tracks, query), [tracks, query])
  const filtered = useMemo(
    () => matches.filter(filters[filter]),
    [matches, filter],
  )
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const current = Math.min(pageCount, page)
  const visible = filtered.slice((current - 1) * pageSize, current * pageSize)

  const markImported = () => {
    setTracks((items) =>
      items.map((item) =>
        item.id === editing.id ? { ...item, imported: true } : item,
      ),
    )
  }

  return (
    <section className={styles.page}>
      <Title title="刮削整理" />
      <div className={styles.heading}>
        <Typography component="h1" variant="h5">
          刮削整理
        </Typography>
        <Button startIcon={<Refresh />} onClick={refresh} disabled={loading}>
          刷新列表
        </Button>
      </div>
      <Typography variant="body2" color="textSecondary">
        整理后的副本会导入整理库，占用额外空间。原文件保持不变。
      </Typography>
      <DedupSummary {...dedup} />
      <BatchPanel onImported={refresh} />
      <Typography variant="h6" component="h2">
        单曲编辑
      </Typography>
      <Paper variant="outlined" className={styles.toolbar}>
        <TextField
          type="search"
          variant="outlined"
          size="small"
          className={styles.search}
          placeholder="曲名、歌手、专辑或路径"
          inputProps={{ 'aria-label': '搜索曲目' }}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start">
                <Search />
              </InputAdornment>
            ),
          }}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value)
            setPage(1)
          }}
        />
        <div className={styles.filters}>
          {Object.entries(filters).map(([label, predicate]) => (
            <Chip
              key={label}
              label={`${label} ${matches.filter(predicate).length}`}
              color={label === filter ? 'primary' : 'default'}
              variant={label === filter ? 'default' : 'outlined'}
              aria-pressed={label === filter}
              onClick={() => {
                setFilter(label)
                setPage(1)
              }}
            />
          ))}
        </div>
      </Paper>
      {loading && <LinearProgress aria-label="正在读取曲目" />}
      {indexing && !error && (
        <Alert severity="info">
          正在建立索引，当前列表可能不完整。稍后点「刷新列表」查看最新曲目。
        </Alert>
      )}
      {error && <Alert severity="error">{error}</Alert>}
      {skipped > 0 && (
        <Alert severity="warning">有 {skipped} 个文件无法读取，已跳过。</Alert>
      )}
      {visible.length > 0 ? (
        <>
          <List disablePadding>
            {visible.map((track) => (
              <TrackRow key={track.id} track={track} onEdit={setEditing} />
            ))}
          </List>
          <div className={styles.footer}>
            <Typography variant="body2" color="textSecondary">
              共 {filtered.length} 首
            </Typography>
            {pageCount > 1 && (
              <Pagination
                page={current}
                count={pageCount}
                size="small"
                siblingCount={0}
                onChange={(_, value) => {
                  setPage(value)
                  window.scrollTo(0, 0)
                }}
              />
            )}
          </div>
        </>
      ) : (
        !error && (
          <Typography className={styles.empty} color="textSecondary">
            {loading || indexing
              ? '正在读取曲目…'
              : tracks.length
                ? '没有符合条件的曲目，请切换筛选或修改搜索词。'
                : '还没有曲目。请将音乐文件放入源目录后刷新列表。'}
          </Typography>
        )
      )}
      {editing && (
        <TrackEditor
          track={editing}
          onImported={markImported}
          onClose={() => setEditing(null)}
        />
      )}
    </section>
  )
}

export default function Studio() {
  const { loaded, permissions } = usePermissions()
  if (!loaded) return <LinearProgress />
  return permissions === 'admin' ? (
    <TrackList />
  ) : (
    <Alert severity="warning">仅管理员可整理曲目。</Alert>
  )
}
