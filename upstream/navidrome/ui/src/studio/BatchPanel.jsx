import useStudioText from './useStudioText'
import { useEffect, useState } from 'react'
import {
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  LinearProgress,
  makeStyles,
  MenuItem,
  Paper,
  Switch,
  TextField,
  Typography,
} from '@material-ui/core'
import { Alert } from '@material-ui/lab'
import LibraryMusicOutlined from '@material-ui/icons/LibraryMusicOutlined'
import VisibilityOutlined from '@material-ui/icons/VisibilityOutlined'
import { formatBytes, formatNumber } from '../utils/formatters'
import { cancelBatch, loadBatch, startBatch } from './tracks'

const scopes = ['全部', '已刮削', '未刮削', '车载音乐']
const switches = ['onlyMissing', 'tags', 'cover', 'lyrics']
const active = (job) =>
  ['indexing', 'running', 'cancelling'].includes(job?.status)

const useStyles = makeStyles(
  (theme) => ({
    card: {
      margin: theme.spacing(2, 0, 3),
      padding: theme.spacing(2.5),
      overflowWrap: 'anywhere',
      [theme.breakpoints.down('xs')]: { padding: theme.spacing(1.5) },
    },
    row: {
      display: 'flex',
      flexWrap: 'wrap',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: theme.spacing(1),
    },
    title: {
      display: 'flex',
      alignItems: 'center',
      gap: theme.spacing(1),
    },
    settings: {
      display: 'flex',
      flexWrap: 'wrap',
      alignItems: 'center',
      gap: theme.spacing(1.5, 3),
      margin: theme.spacing(2, 0, 1.5),
    },
    scope: {
      minWidth: 145,
      [theme.breakpoints.down('xs')]: { width: '100%' },
    },
    choices: {
      display: 'grid',
      gridTemplateColumns: 'repeat(4, minmax(0, max-content))',
      columnGap: theme.spacing(2),
      rowGap: theme.spacing(1.25),
      minWidth: 0,
      '& label': { margin: 0, minWidth: 0 },
      '& .MuiFormControlLabel-label': theme.typography.body2,
      [theme.breakpoints.down('md')]: {
        gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
        columnGap: theme.spacing(0.5),
        flexGrow: 1,
      },
      '@media(max-width:380px)': { gridTemplateColumns: '1fr' },
    },
    actions: {
      display: 'flex',
      flexWrap: 'wrap',
      gap: theme.spacing(1),
      [theme.breakpoints.down('xs')]: {
        width: '100%',
        '& button': { flex: '1 1 auto' },
      },
    },
    report: {
      backgroundColor: theme.palette.action.hover,
      borderRadius: theme.shape.borderRadius,
      padding: theme.spacing(1.5, 2),
      marginTop: theme.spacing(1.5),
      fontVariantNumeric: 'tabular-nums',
      '& .MuiLinearProgress-root': {
        margin: theme.spacing(1, 0),
        borderRadius: 4,
      },
      '& summary': { cursor: 'pointer', marginTop: theme.spacing(1) },
      '& ul': {
        maxHeight: 160,
        overflowY: 'auto',
        paddingLeft: theme.spacing(2.5),
      },
    },
    stats: {
      display: 'flex',
      flexWrap: 'wrap',
      gap: theme.spacing(0.5, 2),
      margin: theme.spacing(1, 0),
    },
    dialogActions: { padding: theme.spacing(2), flexWrap: 'wrap' },
  }),
  { name: 'SunrainBatch' },
)

function BatchOptions({ job }) {
  const styles = useStyles()
  const { t } = useStudioText()
  // Pending review always requires all four options. For normal jobs the
  // editable form defaults and result counts say nothing about the saved flags.
  const flags = job.pendingAuto
    ? ['lyrics']
    : ['lyrics', 'cover', 'tags', 'onlyMissing']
  return (
    <Typography variant="body2" component="div" className={styles.stats}>
      {flags.map((name) => {
        const enabled = job.pendingAuto ? true : job.options?.[name]
        if (typeof enabled !== 'boolean' && name !== 'lyrics') return null
        let label = 'batchUnknown'
        if (enabled === false) label = 'batchOff'
        if (enabled === true) {
          label = job.dryRun ? 'batchSelected' : 'batchOn'
          if (
            !job.dryRun &&
            job.pendingAuto &&
            job.phase === 'match' &&
            job.status === 'running'
          )
            label = 'batchLyricsWaiting'
        }
        return (
          <span key={name}>
            {t(name)} · <strong>{t(label)}</strong>
          </span>
        )
      })}
    </Typography>
  )
}

function Report({ job, pending, onCancel, inplace }) {
  const styles = useStyles()
  const { t, message, note } = useStudioText()
  if (!job || job.status === 'idle') return null
  const busy = active(job)
  const known = job.total > 0 && job.status !== 'indexing'
  const phase =
    job.pendingAuto &&
    { match: 'reviewMatch', enrich: 'reviewEnrich' }[job.phase]
  const metrics = {
    ...(job.pendingAuto
      ? { identified: job.recognized }
      : { eligible: job.eligible }),
    ...(!job.dryRun && {
      ...(!job.pendingAuto && {
        [inplace ? 'updated' : 'imported']: job.imported,
        tagCount: job.tags,
      }),
      coverCount: job.covers,
      lyricsAdded: job.lyrics,
    }),
    skipped: job.skipped,
    errors: job.errors,
  }
  return (
    <div className={styles.report}>
      <div className={styles.row}>
        <Typography variant="subtitle2" role="status">
          {t(job.scope)} · {t(job.dryRun ? 'preview' : phase || 'organize')} ·{' '}
          {t(job.status)}
          {known &&
            ` · ${formatNumber(job.processed)} / ${t('trackCount', { smart_count: job.total })}`}
        </Typography>
        {busy && (
          <Button
            size="small"
            variant="outlined"
            disabled={pending || job.status === 'cancelling'}
            onClick={onCancel}
          >
            {t('cancelBatch')}
          </Button>
        )}
      </div>
      {busy && <BatchOptions job={job} />}
      {busy && (job.dryRun || job.pendingAuto) && (
        <Typography variant="body2" color="textSecondary">
          {t(job.dryRun ? 'previewInfo' : 'reviewScope')}
        </Typography>
      )}
      {busy && (
        <LinearProgress
          aria-label={t('progress')}
          variant={known ? 'determinate' : 'indeterminate'}
          value={
            known
              ? Math.min(100, ((job.processed || 0) / job.total) * 100)
              : undefined
          }
        />
      )}
      {busy && job.current && (
        <Typography variant="body2" noWrap title={job.current}>
          {job.current}
        </Typography>
      )}
      <Typography variant="body2" component="div" className={styles.stats}>
        {Object.entries(metrics).map(([label, count]) => (
          <span key={label}>
            {t(label)} <strong>{formatNumber(count)}</strong>
          </span>
        ))}
        {!job.pendingAuto && (
          <span>
            {t(
              inplace
                ? 'largestTrack'
                : job.dryRun
                  ? 'sourceEstimate'
                  : 'processedSize',
            )}{' '}
            {formatBytes(job.bytes || 0, 1)}
          </span>
        )}
      </Typography>
      {inplace && job.bytes > 0 && (
        <Typography variant="body2" color="textSecondary">
          {t('temporarySpace')}
        </Typography>
      )}
      {job.message && !(phase && job.status === 'running') && (
        <Typography
          variant="body2"
          color={job.status === 'failed' ? 'error' : 'textSecondary'}
        >
          {message(job.message)}
        </Typography>
      )}
      {!!job.notes?.length && (
        <Typography component="details" variant="body2">
          <summary>{t('notes')}</summary>
          <ul>
            {job.notes.map((entry, i) => (
              <li key={i}>{note(entry)}</li>
            ))}
          </ul>
        </Typography>
      )}
    </div>
  )
}

export default function BatchPanel({ onImported, inplace }) {
  const styles = useStyles()
  const { t, message } = useStudioText()
  const [options, setOptions] = useState({
    scope: '全部',
    onlyMissing: true,
    tags: true,
    cover: true,
    lyrics: true,
  })
  const [job, setJob] = useState(null)
  const [pending, setPending] = useState(true)
  const [error, setError] = useState('')
  const [command, setCommand] = useState(null)
  const [confirming, setConfirming] = useState(false)
  const [accepted, setAccepted] = useState(false)
  const busy = active(job)
  const locked = pending || busy || !!error
  const empty = !options.tags && !options.cover && !options.lyrics

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let timer
    let refreshOnFinish = !!command
    async function update(action) {
      try {
        const next = await action(signal)
        if (signal.aborted) return
        setJob(next)
        if (active(next)) {
          refreshOnFinish = true
          timer = setTimeout(() => update(loadBatch), 2000)
        } else if (refreshOnFinish && !next.dryRun && next.imported > 0) {
          onImported()
        }
      } catch (err) {
        if (!signal.aborted) setError(err.message)
      } finally {
        if (!signal.aborted) setPending(false)
      }
    }
    update(command?.action || loadBatch)
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [command, onImported])

  function submit(action) {
    if (pending) return
    setError('')
    setPending(true)
    setCommand({ action })
  }

  function start(dryRun) {
    if (locked || empty || (!dryRun && (!confirming || !accepted))) return
    setConfirming(false)
    submit(() =>
      startBatch({ ...options, dryRun, ...(inplace && { inplace: true }) }),
    )
  }

  return (
    <Paper component="section" variant="outlined" className={styles.card}>
      <div className={styles.row}>
        <Typography component="h2" variant="h6" className={styles.title}>
          <LibraryMusicOutlined color="primary" />
          {t('batch')}
        </Typography>
        {!(busy && job.pendingAuto) && (
          <Typography variant="caption" color="textSecondary">
            {t('batchInfo')}
          </Typography>
        )}
      </div>
      {!busy && (
        <>
          <div className={styles.settings}>
            <TextField
              select
              id="batch-scope"
              variant="outlined"
              size="small"
              label={t('scope')}
              className={styles.scope}
              disabled={locked}
              value={options.scope}
              onChange={(event) =>
                setOptions({ ...options, scope: event.target.value })
              }
            >
              {scopes.map((scope) => (
                <MenuItem key={scope} value={scope}>
                  {t(scope)}
                </MenuItem>
              ))}
            </TextField>
            <div className={styles.choices}>
              {switches.map((key) => (
                <FormControlLabel
                  key={key}
                  label={t(key)}
                  disabled={locked}
                  control={
                    <Switch
                      size="small"
                      color="primary"
                      checked={options[key]}
                      onChange={(_, value) =>
                        setOptions({ ...options, [key]: value })
                      }
                    />
                  }
                />
              ))}
            </div>
          </div>
          <div className={styles.row}>
            <Typography
              variant="body2"
              color={empty ? 'error' : 'textSecondary'}
            >
              {empty ? t('chooseOption') : t('previewInfo')}
            </Typography>
            <div className={styles.actions}>
              <Button
                variant="contained"
                color="primary"
                disableElevation
                disabled={locked || empty}
                startIcon={<VisibilityOutlined />}
                onClick={() => start(true)}
              >
                {t('previewButton')}
              </Button>
              <Button
                variant="outlined"
                color="primary"
                disabled={locked || empty}
                onClick={() => {
                  setAccepted(false)
                  setConfirming(true)
                }}
              >
                {t('runButton')}
              </Button>
            </div>
          </div>
          <Typography component="p" variant="caption" color="textSecondary">
            {t('privacy')} {t(inplace ? 'originalExclusions' : 'exclusions')}
          </Typography>
        </>
      )}
      {pending && <LinearProgress aria-label={t('syncing')} />}
      {error && (
        <Alert
          severity="error"
          action={
            <Button
              color="inherit"
              size="small"
              onClick={() => submit(loadBatch)}
            >
              {t('retry')}
            </Button>
          }
        >
          {message(error)}
        </Alert>
      )}
      <Report
        inplace={job?.inplace ?? inplace}
        job={job}
        pending={pending}
        onCancel={() => submit(cancelBatch)}
      />
      <Dialog
        open={confirming}
        onClose={() => setConfirming(false)}
        aria-labelledby="batch-confirm"
        fullWidth
        maxWidth="xs"
      >
        <DialogTitle id="batch-confirm">
          {t(inplace ? 'confirmOriginals' : 'confirmScope', {
            scope: t(options.scope),
          })}
        </DialogTitle>
        <DialogContent dividers>
          <Typography gutterBottom>
            {switches
              .filter((key) => options[key])
              .map((key) => t(key))
              .join(' · ')}
          </Typography>
          <Typography variant="body2" paragraph>
            {options.onlyMissing ? t('missingOnlyInfo') : t('allInfo')}{' '}
            {t('noFilters')} {t('privacy')}
          </Typography>
          {inplace ? (
            <Alert severity="warning">
              {t('originalBatchInfo')} {t('temporarySpace')}
            </Alert>
          ) : (
            <Typography variant="body2" paragraph>
              {t('copiesInfo')}
            </Typography>
          )}
          <FormControlLabel
            label={t(inplace ? 'originalConsent' : 'consent')}
            control={
              <Checkbox
                color="primary"
                checked={accepted}
                onChange={(_, value) => setAccepted(value)}
              />
            }
          />
        </DialogContent>
        <DialogActions className={styles.dialogActions}>
          <Button onClick={() => setConfirming(false)}>{t('back')}</Button>
          <Button
            variant="contained"
            color="primary"
            disabled={!accepted || locked}
            onClick={() => start(false)}
          >
            {t(inplace ? 'writeOriginals' : 'confirm')}
          </Button>
        </DialogActions>
      </Dialog>
    </Paper>
  )
}
