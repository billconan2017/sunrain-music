import useStudioText from './useStudioText'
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
import {
  filters,
  originalFilters,
  loadTracks,
  missing,
  searchTracks,
} from './tracks'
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
      flexWrap: 'wrap',
      marginBottom: theme.spacing(1),
    },
    review: {
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      flexWrap: 'wrap',
      gap: theme.spacing(1),
      padding: theme.spacing(1.5, 2),
      marginBottom: theme.spacing(2),
      borderLeft: `4px solid ${theme.palette.primary.main}`,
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
      gridTemplateColumns: '38px minmax(0, 1fr) auto 56px 120px',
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

function DedupSummary({ originals, duplicates, dedupPending, inplace }) {
  const styles = useStyles()
  const { t } = useStudioText()
  if (originals == null) return null
  return (
    <div className={styles.dedup}>
      <Typography component="div" variant="body2" className={styles.counts}>
        <Typography variant="subtitle2" color="primary" component="span">
          {t('dedup')}
        </Typography>
        <span>
          {t('originals')} <strong>{formatNumber(originals)}</strong>
        </span>
        <span>
          {t('merged')} <strong>{formatNumber(duplicates)}</strong>
        </span>
        <span>
          {t('comparing')} <strong>{formatNumber(dedupPending)}</strong>
        </span>
      </Typography>
      <Typography component="p" variant="caption" color="textSecondary">
        {t(inplace ? 'originalDedupInfo' : 'dedupInfo')}
        {dedupPending > 0 && ' ' + t('comparisonPending')}
      </Typography>
    </div>
  )
}

const TrackRow = ({ track, onEdit, inplace }) => {
  const styles = useStyles()
  const { t } = useStudioText()
  const gaps = Object.keys(missing).filter((key) => missing[key](track))
  const imported = !inplace && track.imported
  const parts = track.path.split(/[\\/]/)
  const filename = parts.pop()
  return (
    <ListItem
      button
      className={styles.row}
      onClick={() => onEdit(track)}
      disabled={imported || !!track.readonly}
      title={track.path}
    >
      <span className={styles.icon}>
        <MusicNote />
      </span>
      <div className={styles.details}>
        <Typography noWrap>{track.title || filename}</Typography>
        <Typography variant="body2" color="textSecondary" noWrap>
          {[
            t(parts[0]),
            track.artist || t('artistUnknown'),
            track.album,
            track.year,
          ]
            .filter(Boolean)
            .join(' · ')}
        </Typography>
      </div>
      <Typography variant="caption" color="textSecondary">
        {!track.readonly && gaps.map((key) => t(key)).join(' · ')}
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
          t('playOnly')
        ) : imported ? (
          <>
            <CheckCircleOutline fontSize="small" />
            {t('imported')}
          </>
        ) : (
          t('edit')
        )}
      </Typography>
    </ListItem>
  )
}

const TrackList = () => {
  const styles = useStyles()
  const { t, message } = useStudioText()
  const [tracks, setTracks] = useState([])
  const [reviewPending, setReviewPending] = useState(0)
  const [inplace, setInplace] = useState(null)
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
        setInplace(result.inplace === true)
        const all = result.tracks || []
        const published = all.filter((track) => track.published !== false)
        setTracks(published)
        setReviewPending(result.reviewPending ?? all.length - published.length)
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

  const choices = inplace ? originalFilters : filters
  const activeFilter = choices[filter] ? filter : '全部'
  const matches = useMemo(() => searchTracks(tracks, query), [tracks, query])
  const filtered = useMemo(
    () => matches.filter(choices[activeFilter]),
    [matches, choices, activeFilter],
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
      <Title title={t('studio')} />
      <div className={styles.heading}>
        <Typography component="h1" variant="h5">
          {t('studio')}
        </Typography>
        <Button startIcon={<Refresh />} onClick={refresh} disabled={loading}>
          {t('refresh')}
        </Button>
      </div>
      {inplace !== null && (
        <Paper variant="outlined" className={styles.review}>
          <div>
            <Typography variant="subtitle1" component="h2">
              {t('reviewPending', { smart_count: reviewPending })}
            </Typography>
            <Typography variant="body2" color="textSecondary">
              {t('publishedOnly', { smart_count: tracks.length })}
            </Typography>
          </div>
          <Button
            component="a"
            href="/app/review.html"
            variant="contained"
            color="primary"
          >
            {t('openReview')}
          </Button>
        </Paper>
      )}
      {inplace === true && (
        <Alert severity="warning">{t('originalIntro')}</Alert>
      )}
      {inplace === false && (
        <Typography variant="body2" color="textSecondary">
          {t('intro')}
        </Typography>
      )}
      <DedupSummary {...dedup} inplace={inplace} />
      {inplace !== null && (
        <BatchPanel
          key={`batch-${inplace}`}
          inplace={inplace}
          onImported={refresh}
        />
      )}
      <Typography variant="h6" component="h2">
        {t('single')}
      </Typography>
      <Paper variant="outlined" className={styles.toolbar}>
        <TextField
          type="search"
          variant="outlined"
          size="small"
          className={styles.search}
          placeholder={t('searchPlaceholder')}
          inputProps={{ 'aria-label': t('search') }}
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
          {inplace !== null &&
            Object.entries(choices).map(([label, predicate]) => (
              <Chip
                key={label}
                label={`${t(label)} ${matches.filter(predicate).length}`}
                color={label === activeFilter ? 'primary' : 'default'}
                variant={label === activeFilter ? 'default' : 'outlined'}
                aria-pressed={label === activeFilter}
                onClick={() => {
                  setFilter(label)
                  setPage(1)
                }}
              />
            ))}
        </div>
      </Paper>
      {loading && <LinearProgress aria-label={t('reading')} />}
      {indexing && !error && (
        <Alert severity="info">{t('indexingNotice')}</Alert>
      )}
      {error && <Alert severity="error">{message(error)}</Alert>}
      {skipped > 0 && (
        <Alert severity="warning">
          {t('skippedFiles', { smart_count: skipped })}
        </Alert>
      )}
      {visible.length > 0 ? (
        <>
          <List disablePadding>
            {visible.map((track) => (
              <TrackRow
                key={track.id}
                track={track}
                inplace={inplace}
                onEdit={setEditing}
              />
            ))}
          </List>
          <div className={styles.footer}>
            <Typography variant="body2" color="textSecondary">
              {t('trackCount', { smart_count: filtered.length })}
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
              ? t('reading') + '…'
              : tracks.length
                ? t('noMatches')
                : t('noTracks')}
          </Typography>
        )
      )}
      {editing && (
        <TrackEditor
          key={`editor-${inplace}`}
          inplace={inplace}
          track={editing}
          onImported={inplace ? refresh : markImported}
          onClose={() => setEditing(null)}
        />
      )}
    </section>
  )
}

export default function Studio() {
  const { t } = useStudioText()
  const { loaded, permissions } = usePermissions()
  if (!loaded) return <LinearProgress />
  return permissions === 'admin' ? (
    <TrackList />
  ) : (
    <Alert severity="warning">{t('adminOnly')}</Alert>
  )
}
