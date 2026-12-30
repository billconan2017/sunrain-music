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
  List,
  ListItem,
  ListItemText,
  makeStyles,
  TextField,
  Typography,
} from '@material-ui/core'
import { Alert } from '@material-ui/lab'
import SearchIcon from '@material-ui/icons/Search'
import { formatBytes, formatDuration } from '../utils/formatters'
import { fieldLabels, findCandidates, importTrack, readFields } from './tracks'

const useStyles = makeStyles((theme) => ({
  fields: {
    display: 'grid',
    gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
    gap: theme.spacing(2),
    margin: theme.spacing(2, 0),
    [theme.breakpoints.down('xs')]: {
      gridTemplateColumns: 'minmax(0, 1fr)',
    },
  },
  heading: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: theme.spacing(1),
    flexWrap: 'wrap',
    marginTop: theme.spacing(1.5),
  },
  candidates: {
    maxHeight: 210,
    overflowY: 'auto',
    marginTop: theme.spacing(1),
    border: `1px solid ${theme.palette.divider}`,
    borderRadius: theme.shape.borderRadius,
  },
  content: {
    overflowWrap: 'anywhere',
    '& .MuiAlert-root': { marginTop: theme.spacing(1) },
  },
  local: {
    padding: theme.spacing(1.5),
    marginTop: theme.spacing(1.5),
    borderRadius: theme.shape.borderRadius,
    backgroundColor: theme.palette.action.hover,
  },
  prediction: {
    display: 'grid',
    gridTemplateColumns: 'minmax(0, 1fr) auto',
    alignItems: 'center',
    gap: theme.spacing(1),
    marginTop: theme.spacing(1),
    '& button': { minWidth: 0 },
  },
  actions: { padding: theme.spacing(2), flexWrap: 'wrap' },
}))

export default function TrackEditor({ track, onClose, onImported, inplace }) {
  const styles = useStyles()
  const { t, message } = useStudioText()
  const [fields, setFields] = useState(() => readFields(track))
  const [cover, setCover] = useState(false)
  const [lyrics, setLyrics] = useState(false)
  const [candidates, setCandidates] = useState(null)
  const [searching, setSearching] = useState(false)
  const [saving, setSaving] = useState(false)
  const [accepted, setAccepted] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const predictions = Object.entries({
    title: track.predictedTitle,
    artist: track.predictedArtist,
  }).filter(([key, value]) => value && !track[key]?.trim())
  const previous = readFields(track)
  const changes = Object.fromEntries(
    Object.entries(fields).filter(
      ([key, value]) => value.trim() && value.trim() !== previous[key],
    ),
  )
  const blocked =
    saving ||
    searching ||
    !!track.readonly ||
    (inplace
      ? !accepted || (!cover && !lyrics && !Object.keys(changes).length)
      : track.imported)

  useEffect(() => {
    if (!searching) return
    const controller = new AbortController()
    const { signal } = controller
    setError('')
    setCandidates(null)
    findCandidates(track.id, signal)
      .then((data) => {
        if (!signal.aborted) setCandidates(data.candidates)
      })
      .catch((err) => {
        if (!signal.aborted) setError(err.message)
      })
      .finally(() => {
        if (!signal.aborted) setSearching(false)
      })
    return () => controller.abort()
  }, [searching, track.id])

  function applyMatch(candidate) {
    const match = readFields(candidate)
    const next = { ...fields }
    for (const key of Object.keys(match)) {
      if (match[key].trim()) next[key] = match[key]
    }
    setFields(next)
    setCandidates(null)
  }

  async function saveTrack() {
    if (blocked || result) return
    setSaving(true)
    setError('')
    try {
      const data = await importTrack(
        track.id,
        inplace ? changes : fields,
        cover,
        lyrics,
        inplace,
      )
      setResult(data)
      if (!inplace || data.path) onImported()
    } catch (err) {
      setError(err.message)
      setAccepted(false)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog
      open
      fullWidth
      maxWidth="sm"
      onClose={saving ? undefined : onClose}
      aria-labelledby="track-editor-title"
    >
      <DialogTitle id="track-editor-title">
        {result
          ? t(
              inplace
                ? result.path
                  ? 'updatedTitle'
                  : 'unchanged'
                : 'importedTitle',
            )
          : t(inplace ? 'editOriginal' : 'editTitle')}
      </DialogTitle>
      <DialogContent dividers className={styles.content}>
        {result ? (
          <Alert severity={inplace && !result.path ? 'info' : 'success'}>
            {message(result.message)}
            {result.path && (
              <Typography variant="body2">{result.path}</Typography>
            )}
          </Alert>
        ) : (
          <>
            <Typography variant="body2" color="textSecondary">
              {t('original')} · {track.path}
              {track.duration > 0 && ' · ' + formatDuration(track.duration)}
              {inplace &&
                track.bytes > 0 &&
                ' · ' + formatBytes(track.bytes, 1)}
            </Typography>
            {predictions.length > 0 && (
              <div className={styles.local}>
                <Typography variant="subtitle2">{t('guessed')}</Typography>
                <Typography variant="caption" color="textSecondary">
                  {t('localInfo')}
                </Typography>
                {predictions.map(([key, value]) => {
                  const chosen = fields[key] === value
                  return (
                    <div key={key} className={styles.prediction}>
                      <Typography variant="body2">
                        {t(key)} · {value}
                      </Typography>
                      <Button
                        size="small"
                        variant="outlined"
                        color="primary"
                        disabled={saving || chosen}
                        onClick={() => setFields({ ...fields, [key]: value })}
                      >
                        {t(
                          chosen
                            ? 'applied'
                            : key === 'title'
                              ? 'useTitle'
                              : 'useArtist',
                        )}
                      </Button>
                    </div>
                  )
                })}
              </div>
            )}
            <div className={styles.heading}>
              <Typography variant="subtitle2">{t('online')}</Typography>
              <Button
                color="primary"
                variant="outlined"
                size="small"
                startIcon={<SearchIcon />}
                onClick={() => setSearching(true)}
                disabled={searching || saving}
              >
                {searching ? t('searching') : t('find')}
              </Button>
            </div>
            <Typography variant="caption" color="textSecondary">
              {t('matchInfo')}
            </Typography>
            {searching && <LinearProgress />}
            {candidates?.length === 0 && (
              <Alert severity="info">{t('noHit')}</Alert>
            )}
            {candidates?.length > 0 && (
              <List dense disablePadding className={styles.candidates}>
                {candidates.map((item, index) => (
                  <ListItem
                    button
                    key={index}
                    onClick={() => applyMatch(item)}
                    disabled={saving}
                  >
                    <ListItemText
                      primary={[item.title, item.artist]
                        .filter(Boolean)
                        .join(' · ')}
                      secondary={[
                        item.album,
                        item.year,
                        item.track && t('trackNumber', { number: item.track }),
                        item.duration && formatDuration(item.duration),
                        item.source,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    />
                    <Typography color="primary" variant="body2">
                      {t('apply')}
                    </Typography>
                  </ListItem>
                ))}
              </List>
            )}
            <div className={styles.heading}>
              <Typography variant="subtitle2">
                {t(inplace ? 'originalFields' : 'fields')}
              </Typography>
              <Button
                size="small"
                color="primary"
                onClick={() => setFields(readFields(track))}
                disabled={saving}
              >
                {t('reset')}
              </Button>
            </div>
            <div className={styles.fields}>
              {Object.keys(fieldLabels).map((key) => (
                <TextField
                  id={`studio-${key}`}
                  variant="outlined"
                  size="small"
                  key={key}
                  label={t(key)}
                  value={fields[key]}
                  disabled={saving}
                  onChange={(event) =>
                    setFields({ ...fields, [key]: event.target.value })
                  }
                />
              ))}
            </div>
            <FormControlLabel
              control={
                <Checkbox
                  color="primary"
                  checked={cover}
                  onChange={(_, value) => setCover(value)}
                />
              }
              disabled={saving}
              label={t('cover')}
            />
            <FormControlLabel
              control={
                <Checkbox
                  color="primary"
                  checked={lyrics}
                  onChange={(_, value) => setLyrics(value)}
                />
              }
              disabled={saving}
              label={t('lyrics')}
            />
            <Typography variant="body2" color="textSecondary">
              {t(inplace ? 'originalSaveInfo' : 'saveInfo')} {t('privacy')}
            </Typography>
            {inplace && (
              <FormControlLabel
                label={t('confirmOriginal')}
                disabled={saving}
                control={
                  <Checkbox
                    color="primary"
                    checked={accepted}
                    onChange={(_, value) => setAccepted(value)}
                  />
                }
              />
            )}
            {error && <Alert severity="error">{message(error)}</Alert>}
          </>
        )}
      </DialogContent>
      <DialogActions className={styles.actions}>
        <Button onClick={onClose} disabled={saving}>
          {result ? t('finish') : t('cancel')}
        </Button>
        {!result && (
          <Button
            variant="contained"
            color="primary"
            disabled={blocked}
            onClick={saveTrack}
          >
            {saving
              ? t(inplace ? 'writing' : 'saving')
              : t(inplace ? 'writeOriginal' : 'save')}
          </Button>
        )}
      </DialogActions>
    </Dialog>
  )
}
