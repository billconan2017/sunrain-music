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
import { cancelBatch, loadBatch, privacy, startBatch } from './tracks'

const scopes = ['全部', '已刮削', '未刮削', '车载音乐']
const switches = {
  onlyMissing: '仅处理缺项',
  tags: '补文字标签',
  cover: '自动补封面',
  lyrics: '自动补歌词',
}
const statusLabels = {
  indexing: '正在建立索引',
  running: '进行中',
  cancelling: '正在取消',
  cancelled: '已取消',
  done: '已完成',
  failed: '失败',
}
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
      gridTemplateColumns: 'repeat(4, max-content)',
      columnGap: theme.spacing(2),
      rowGap: theme.spacing(1.25),
      '& label': { margin: 0 },
      '& .MuiFormControlLabel-label': theme.typography.body2,
      [theme.breakpoints.down('sm')]: {
        gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
        columnGap: theme.spacing(0.5),
        flexGrow: 1,
      },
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

function Report({ job, pending, onCancel }) {
  const styles = useStyles()
  if (!job || job.status === 'idle') return null
  const busy = active(job)
  const known = job.total > 0 && job.status !== 'indexing'
  const metrics = {
    符合条件: job.eligible,
    ...(!job.dryRun && {
      已导入: job.imported,
      标签: job.tags,
      封面: job.covers,
      歌词: job.lyrics,
    }),
    跳过: job.skipped,
    出错: job.errors,
  }
  return (
    <div className={styles.report}>
      <div className={styles.row}>
        <Typography variant="subtitle2" role="status">
          {job.scope} · {job.dryRun ? '预览' : '整理'}
          {statusLabels[job.status]}
          {known &&
            ` · ${formatNumber(job.processed)} / ${formatNumber(job.total)} 首`}
        </Typography>
        {busy && (
          <Button
            size="small"
            variant="outlined"
            disabled={pending || job.status === 'cancelling'}
            onClick={onCancel}
          >
            取消任务
          </Button>
        )}
      </div>
      {busy && (
        <LinearProgress
          aria-label="批量整理进度"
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
            {label} <strong>{formatNumber(count)}</strong>
          </span>
        ))}
        <span>
          {job.dryRun ? '预计源文件大小' : '已处理源文件'}{' '}
          {formatBytes(job.bytes || 0, 1)}
        </span>
      </Typography>
      {job.message && (
        <Typography
          variant="body2"
          color={job.status === 'failed' ? 'error' : 'textSecondary'}
        >
          {job.message}
        </Typography>
      )}
      {!!job.notes?.length && (
        <Typography component="details" variant="body2">
          <summary>查看任务记录与跳过原因</summary>
          <ul>
            {job.notes.map((note, i) => (
              <li key={i}>{note}</li>
            ))}
          </ul>
        </Typography>
      )}
    </div>
  )
}

export default function BatchPanel({ onImported }) {
  const styles = useStyles()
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
    submit(() => startBatch({ ...options, dryRun }))
  }

  return (
    <Paper component="section" variant="outlined" className={styles.card}>
      <div className={styles.row}>
        <Typography component="h2" variant="h6" className={styles.title}>
          <LibraryMusicOutlined color="primary" />
          全库批量整理
        </Typography>
        <Typography variant="caption" color="textSecondary">
          按所选目录处理，不受下方搜索和筛选影响
        </Typography>
      </div>
      {!busy && (
        <>
          <div className={styles.settings}>
            <TextField
              select
              id="batch-scope"
              variant="outlined"
              size="small"
              label="整理范围"
              className={styles.scope}
              disabled={locked}
              value={options.scope}
              onChange={(event) =>
                setOptions({ ...options, scope: event.target.value })
              }
            >
              {scopes.map((scope) => (
                <MenuItem key={scope} value={scope}>
                  {scope}
                </MenuItem>
              ))}
            </TextField>
            <div className={styles.choices}>
              {Object.entries(switches).map(([key, label]) => (
                <FormControlLabel
                  key={key}
                  label={label}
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
              {empty
                ? '请至少选择一项要补全的内容。'
                : '预览只统计符合条件的曲目，不对外查询，也不写入文件。'}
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
                仅预览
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
                批量执行…
              </Button>
            </div>
          </div>
          <Typography component="p" variant="caption" color="textSecondary">
            {privacy}已导入和仅播放的曲目会跳过。
          </Typography>
        </>
      )}
      {pending && <LinearProgress aria-label="正在同步任务" />}
      {error && (
        <Alert
          severity="error"
          action={
            <Button
              color="inherit"
              size="small"
              onClick={() => submit(loadBatch)}
            >
              刷新状态
            </Button>
          }
        >
          {error}
        </Alert>
      )}
      <Report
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
          确认批量整理「{options.scope}」？
        </DialogTitle>
        <DialogContent dividers>
          <Typography gutterBottom>
            {Object.entries(switches)
              .filter(([key]) => options[key])
              .map(([, label]) => label)
              .join(' · ')}
          </Typography>
          <Typography variant="body2" paragraph>
            {options.onlyMissing
              ? '只处理缺项的曲目。'
              : '已关闭「仅处理缺项」，资料齐全的曲目也会纳入范围。'}
            单曲列表的搜索和筛选不会缩小整理范围。{privacy}
          </Typography>
          <Typography variant="body2" paragraph>
            新副本将占用整理库空间，不会覆盖原文件。取消任务会保留已经导入的副本。
          </Typography>
          <FormControlLabel
            label="同意在线查询并保存副本"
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
          <Button onClick={() => setConfirming(false)}>返回</Button>
          <Button
            variant="contained"
            color="primary"
            disabled={!accepted || locked}
            onClick={() => start(false)}
          >
            确认执行
          </Button>
        </DialogActions>
      </Dialog>
    </Paper>
  )
}
