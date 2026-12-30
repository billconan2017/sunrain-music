import { TranslationProvider } from 'ra-core'
import { Provider } from 'react-redux'
import { createStore } from 'redux'
import LanguageToggle from '../layout/LanguageToggle'
import provider from '../i18n/provider'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { usePermissions } from 'react-admin'
import httpClient from '../dataProvider/httpClient'
import Studio from './Studio'
import { missing } from './tracks'

vi.mock('react-admin', async () => ({
  ...(await import('ra-core')),
  Title: () => null,
  usePermissions: vi.fn(),
}))
vi.mock('../dataProvider', () => ({ default: {} }))
vi.mock('../dataProvider/httpClient', () => ({ default: vi.fn() }))

function renderStudio() {
  const store = createStore((state = {}) => state)
  return render(
    <Provider store={store}>
      <TranslationProvider i18nProvider={provider}>
        <>
          <LanguageToggle />
          <Studio />
        </>
      </TranslationProvider>
    </Provider>,
  )
}

const source = {
  id: 'test-1',
  path: 'demo/小雨.flac',
  title: '小雨',
  artist: 'Test',
  lyrics: true,
  cover: false,
  imported: false,
}
const copied = {
  ...source,
  id: 'test-2',
  title: '晴天',
  path: 'demo/晴天.flac',
  album: '晴',
  lyrics: false,
  cover: true,
  imported: true,
}

beforeEach(() => {
  vi.resetAllMocks()
  usePermissions.mockReturnValue({ loaded: true, permissions: 'admin' })
})

function mockLibrary(tracks, { job = { status: 'idle' }, ...library } = {}) {
  httpClient.mockImplementation(async (url) => {
    if (url === '/studio/api/batch') return { json: job }
    if (url === '/studio/api/tracks') return { json: { tracks, ...library } }
    throw new Error('Unexpected request to ' + url)
  })
}

it('recognizes missing and placeholder album names', () => {
  for (const album of [
    undefined,
    null,
    '',
    ' 未分类专辑 ',
    '未知专辑',
    '[Unknown Album]',
  ]) {
    expect(missing.缺专辑({ album })).toBe(true)
  }
  expect(missing.缺专辑({ album: '未知专辑的故事' })).toBe(false)
})

it('does not read any tracks for regular users', () => {
  usePermissions.mockReturnValue({ loaded: true, permissions: 'regular' })
  renderStudio()
  expect(httpClient).not.toHaveBeenCalled()
})

it('reports deduplication and only copies individual predictions on explicit selection', async () => {
  mockLibrary(
    [
      {
        ...source,
        title: '',
        artist: '',
        predictedArtist: '推测歌手',
        predictedTitle: '推测曲名',
      },
    ],
    { originals: 12, duplicates: 6, dedupPending: 3 },
  )
  renderStudio()
  expect(await screen.findByText('全库自动去重')).toBeInTheDocument()
  expect(screen.getByText('原文件')).toHaveTextContent('原文件 12')
  expect(screen.getByText('已合并')).toHaveTextContent('已合并 6')
  expect(screen.getByText('声音比对中')).toHaveTextContent('声音比对中 3')
  fireEvent.click(screen.getByText('小雨.flac'))
  expect(screen.getByLabelText('歌手')).toHaveValue('')
  expect(screen.getByLabelText('曲名')).toHaveValue('')
  fireEvent.click(screen.getByText('采用歌手'))
  expect(screen.getByLabelText('歌手')).toHaveValue('推测歌手')
  expect(screen.getByLabelText('曲名')).toHaveValue('')
  fireEvent.click(screen.getByText('采用曲名'))
  expect(screen.getByLabelText('曲名')).toHaveValue('推测曲名')
  fireEvent.click(screen.getByText('恢复原标签'))
  expect(screen.getByLabelText('曲名')).toHaveValue('')
  expect(screen.getByLabelText('歌手')).toHaveValue('')
  expect(httpClient).toHaveBeenCalledTimes(2)
})

it('filters original metadata and blocks duplicate imports', async () => {
  mockLibrary([source, copied])
  renderStudio()
  fireEvent.click(await screen.findByText('缺封面 1'))
  expect(screen.getByText('小雨')).toBeInTheDocument()
  expect(screen.queryByText('晴天')).toBeNull()
  fireEvent.click(screen.getByText('缺歌词 1'))
  expect(screen.queryByText('小雨')).toBeNull()
  expect(screen.getByText('晴天').closest('[role="button"]')).toHaveAttribute(
    'aria-disabled',
    'true',
  )
  fireEvent.click(screen.getByText('全部 2'))
  fireEvent.change(screen.getByLabelText('搜索曲目'), {
    target: { value: 'test DEMO/小雨' },
  })
  expect(screen.queryByText('晴天')).toBeNull()
  expect(screen.getByText('小雨')).toBeInTheDocument()
  expect(httpClient).toHaveBeenCalledTimes(2)
})

it('queries only on demand and writes only the chosen fields to a copy', async () => {
  mockLibrary([source])
  renderStudio()
  fireEvent.click(await screen.findByText('小雨'))
  expect(httpClient).toHaveBeenCalledTimes(2)
  httpClient
    .mockResolvedValueOnce({
      json: { candidates: [{ album: '天气', year: '2024', title: '小雨' }] },
    })
    .mockResolvedValueOnce({
      json: { path: 'test/copy.flac', message: '完成复制' },
    })

  fireEvent.click(screen.getByText('查询匹配'))
  fireEvent.click(await screen.findByText('采用'))
  expect(httpClient).toHaveBeenNthCalledWith(
    3,
    '/studio/api/tracks/test-1/candidates',
    expect.anything(),
  )
  fireEvent.change(screen.getByLabelText('曲序'), { target: { value: '1' } })
  fireEvent.click(screen.getByText('导入整理库'))
  expect(await screen.findByText('test/copy.flac')).toBeInTheDocument()
  expect(httpClient).toHaveBeenCalledTimes(4)
  const [url, options] = httpClient.mock.calls[3]
  expect(url).toBe('/studio/api/tracks/test-1/import')
  expect(options.method).toBe('POST')
  expect(JSON.parse(options.body)).toEqual({
    cover: false,
    lyrics: false,
    fields: {
      title: '小雨',
      artist: 'Test',
      album: '天气',
      albumArtist: '',
      year: '2024',
      track: '1',
    },
  })
  fireEvent.click(screen.getByText('完成'))
  expect(screen.queryByText('编辑标签')).toBeNull()
})

it('only previews by default and requires consent to process a batch', async () => {
  mockLibrary([source])
  renderStudio()
  await waitFor(() =>
    expect(screen.getByText('仅预览').closest('button')).toBeEnabled(),
  )
  fireEvent.click(screen.getByLabelText('自动补歌词'))
  const job = {
    scope: '全部',
    status: 'done',
    dryRun: true,
    eligible: 1,
    bytes: 2097152,
  }
  httpClient.mockResolvedValueOnce({ json: job })
  fireEvent.click(screen.getByText('仅预览'))
  expect(await screen.findByText(/预计源文件大小.*2 MB/)).toBeInTheDocument()
  const expected = {
    scope: '全部',
    dryRun: true,
    onlyMissing: true,
    lyrics: false,
    cover: true,
    tags: true,
  }
  expect(httpClient).toHaveBeenLastCalledWith(
    '/studio/api/batch',
    expect.objectContaining({ method: 'POST', body: expect.any(String) }),
  )
  expect(JSON.parse(httpClient.mock.calls[2][1].body)).toEqual(expected)
  fireEvent.click(screen.getByText('批量执行…'))
  const confirm = screen.getByText('确认执行').closest('button')
  expect(confirm).toBeDisabled()
  expect(httpClient).toHaveBeenCalledTimes(3)
  fireEvent.click(screen.getByLabelText('同意在线查询并保存副本'))
  httpClient.mockResolvedValueOnce({
    json: { ...job, dryRun: false, imported: 1 },
  })
  fireEvent.click(confirm)
  await waitFor(() => expect(httpClient).toHaveBeenCalledTimes(5))
  expect(JSON.parse(httpClient.mock.calls[3][1].body)).toEqual({
    ...expected,
    dryRun: false,
  })
  expect(httpClient.mock.calls[4][0]).toBe('/studio/api/tracks')
})

it('restores and cancels an active job, disables read-only rows and flags partial indexing', async () => {
  const job = { scope: '车载音乐', status: 'running', total: 10, processed: 4 }
  mockLibrary([{ ...source, readonly: true }], { job, indexing: true })
  renderStudio()
  expect(await screen.findByText(/正在建立索引，当前列表/)).toBeInTheDocument()
  expect(screen.getByText('仅播放').closest('[role="button"]')).toHaveAttribute(
    'aria-disabled',
    'true',
  )
  expect(screen.getByLabelText('批量整理进度')).toHaveAttribute(
    'aria-valuenow',
    '40',
  )
  expect(screen.getByText('未记录开关状态').parentElement).toHaveTextContent(
    '自动补歌词 · 未记录开关状态',
  )
  httpClient.mockResolvedValueOnce({
    json: { ...job, status: 'cancelled', notes: ['缺少标签'] },
  })
  fireEvent.click(screen.getByText('取消任务'))
  expect(await screen.findByText('缺少标签')).toBeInTheDocument()
  expect(httpClient).toHaveBeenLastCalledWith(
    '/studio/api/batch/cancel',
    expect.objectContaining({ method: 'POST', body: '{}' }),
  )
  expect(httpClient).toHaveBeenCalledTimes(3)
})

it.each([
  ['match', '第一阶段 · 识别待审曲目', '已开启，等待识别完成', 0],
  ['enrich', '第二阶段 · 补齐资料', '已开启', 4],
])(
  'explains the %s stage and reports actual lyrics added',
  async (phase, heading, state, lyrics) => {
    mockLibrary([source], {
      inplace: true,
      job: {
        scope: '全部',
        status: 'running',
        pendingAuto: true,
        recognized: 9,
        phase,
        lyrics,
      },
    })
    renderStudio()
    expect(await screen.findByRole('status')).toHaveTextContent(heading)
    expect(screen.getByText(state).parentElement).toHaveTextContent(
      '自动补歌词 · ' + state,
    )
    expect(screen.getByText(/只为本次识别成功/)).toBeInTheDocument()
    expect(screen.getByText('已补歌词')).toHaveTextContent('已补歌词 ' + lyrics)
    expect(screen.getByText('已识别')).toHaveTextContent('已识别 9')
  },
)

it.each([false, true])(
  'shows saved flags instead of defaults for dryRun=%s',
  async (dryRun) => {
    mockLibrary([source], {
      job: {
        scope: '全部',
        status: 'running',
        dryRun,
        options: {
          tags: true,
          cover: false,
          lyrics: dryRun,
          onlyMissing: true,
        },
      },
    })
    renderStudio()
    const lyrics = await screen.findByText('自动补歌词 ·')
    expect(lyrics).toHaveTextContent(dryRun ? '已选，仅预览' : '已关闭')
    expect(screen.getByText('自动补封面 ·')).toHaveTextContent('已关闭')
    if (dryRun) {
      expect(screen.getByText(/预览只统计/)).toBeInTheDocument()
      expect(screen.queryByText('已补歌词')).toBeNull()
      expect(screen.queryByText('已导入')).toBeNull()
    }
  },
)

it('relabels an active batch and its notes without restarting, canceling or reloading the list', async () => {
  const job = {
    scope: '未刮削',
    status: 'running',
    total: 42,
    processed: 12,
    notes: [
      '未找到匹配版本的歌词 · 小雨 · 已导入 · 本地同一录音、TheAudioDB',
      '小雨 · 未找到匹配版本的歌词',
    ],
  }
  mockLibrary([source], { job })
  renderStudio()
  await screen.findByText('取消任务')
  fireEvent.click(screen.getByRole('button', { name: 'English' }))
  expect(await screen.findByText('Cancel batch')).toBeEnabled()
  expect(
    screen.getByText('Setting not recorded').parentElement,
  ).toHaveTextContent('Find lyrics · Setting not recorded')
  expect(screen.getByRole('status')).toHaveTextContent(
    'Untagged · Batch · Running · 12 / 42 tracks',
  )
  expect(
    screen.getByText(
      '未找到匹配版本的歌词 · 小雨 · Imported · Local copy of this recording, TheAudioDB',
    ),
  ).toBeInTheDocument()
  expect(
    screen.getByText('小雨 · No lyrics found for this version'),
  ).toBeInTheDocument()
  expect(screen.getByText('No cover 1')).toBeInTheDocument()
  expect(httpClient).toHaveBeenCalledTimes(2)
  fireEvent.click(screen.getByRole('button', { name: '简体中文' }))
  await screen.findByText('取消任务')
  expect(httpClient).toHaveBeenCalledTimes(2)
})

it('asks before editing original tags and reloads the new file identity so it remains editable', async () => {
  mockLibrary([copied, { ...source, readonly: true }], { inplace: true })
  renderStudio()
  expect(
    await screen.findByText(/直接修改 MP3 和 FLAC 原文件/),
  ).toBeInTheDocument()
  expect(screen.queryByText(/未导入|已导入|副本/)).toBeNull()
  expect(screen.getByText('仅播放 1')).toBeInTheDocument()
  fireEvent.click(screen.getByText('可编辑 1'))
  expect(screen.queryByText('小雨')).toBeNull()
  fireEvent.click(screen.getByText('晴天'))
  expect(screen.getByText('编辑原文件标签')).toBeInTheDocument()
  const save = screen.getByText('写回原文件').closest('button')
  fireEvent.change(screen.getByLabelText('曲名'), { target: { value: '晴朗' } })
  fireEvent.change(screen.getByLabelText('专辑'), { target: { value: '' } })
  expect(save).toBeDisabled()
  fireEvent.click(screen.getByLabelText('确认修改此原文件'))
  expect(save).toBeEnabled()
  httpClient
    .mockResolvedValueOnce({
      json: { path: copied.path, message: '已更新原曲标签，扫描后即可显示。' },
    })
    .mockResolvedValueOnce({
      json: {
        inplace: true,
        tracks: [{ ...copied, title: '晴朗', id: 'new-id' }],
      },
    })
  fireEvent.click(save)
  expect(await screen.findByText('已写回原文件')).toBeInTheDocument()
  expect(JSON.parse(httpClient.mock.calls[2][1].body)).toEqual({
    fields: { title: '晴朗' },
    cover: false,
    lyrics: false,
    inplace: true,
  })
  expect(httpClient.mock.calls[3][0]).toBe('/studio/api/tracks')
  fireEvent.click(screen.getByText('完成'))
  fireEvent.click(await screen.findByText('晴朗'))
  expect(screen.getByLabelText('曲名')).toHaveValue('晴朗')
  expect(screen.getByLabelText('确认修改此原文件')).not.toBeChecked()
})

it('shows the largest file, requests explicit batch consent and translates the update report', async () => {
  const job = {
    status: 'done',
    scope: '全部',
    dryRun: true,
    eligible: 5,
    bytes: 2097152,
  }
  mockLibrary([source], { inplace: true })
  renderStudio()
  await waitFor(() =>
    expect(screen.getByText('仅预览').closest('button')).toBeEnabled(),
  )
  httpClient.mockResolvedValueOnce({ json: job })
  fireEvent.click(screen.getByText('仅预览'))
  expect(await screen.findByText(/最大单曲大小.*2 MB/)).toBeInTheDocument()
  expect(screen.getByText(/128 MB/)).toBeInTheDocument()
  expect(JSON.parse(httpClient.mock.calls[2][1].body)).toMatchObject({
    inplace: true,
    dryRun: true,
  })
  fireEvent.click(screen.getByText('批量执行…'))
  const confirm = screen.getByText('确认批量写回').closest('button')
  expect(confirm).toBeDisabled()
  fireEvent.click(screen.getByLabelText('同意在线查询并修改原文件'))
  httpClient.mockResolvedValueOnce({
    json: {
      ...job,
      dryRun: false,
      imported: 2,
      notes: ['小雨 · 已写回 · 本地同一录音、TheAudioDB'],
    },
  })
  fireEvent.click(confirm)
  await waitFor(() => expect(httpClient).toHaveBeenCalledTimes(5))
  expect(JSON.parse(httpClient.mock.calls[3][1].body)).toMatchObject({
    inplace: true,
    dryRun: false,
  })
  expect(screen.getByText('已写回')).toHaveTextContent('已写回 2')
  fireEvent.click(await screen.findByRole('button', { name: 'English' }))
  expect(
    await screen.findByText(/Largest eligible track.*2 MB/),
  ).toBeInTheDocument()
  expect(
    screen.getByText(
      '小雨 · Updated · Local copy of this recording, TheAudioDB',
    ),
  ).toBeInTheDocument()
  expect(screen.queryByText(/Imported|copies/)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '简体中文' }))
  await screen.findByText('已写回')
})

it('clears original file confirmation when the server rejects a stale editing mode', async () => {
  mockLibrary([source], { inplace: true })
  renderStudio()
  fireEvent.click(await screen.findByText('小雨'))
  fireEvent.click(screen.getByLabelText('确认修改此原文件'))
  const save = screen.getByText('写回原文件').closest('button')
  expect(save).toBeDisabled()
  fireEvent.change(screen.getByLabelText('曲名'), {
    target: { value: '小雨点' },
  })
  httpClient.mockRejectedValueOnce({
    status: 409,
    body: { error: '整理方式已变化，请刷新页面再确认' },
  })
  fireEvent.click(save)
  expect(
    await screen.findByText('整理方式已变化，请刷新页面再确认'),
  ).toBeInTheDocument()
  expect(screen.getByLabelText('确认修改此原文件')).not.toBeChecked()
  expect(save).toBeDisabled()
  expect(httpClient).toHaveBeenCalledTimes(3)
})

it('retains the original folder identifier when submitting a preview in English', async () => {
  mockLibrary([source])
  renderStudio()
  await screen.findByText('小雨')
  fireEvent.click(screen.getByRole('button', { name: 'English' }))
  await screen.findByText('Preview')
  expect(screen.getByText('All')).toBeInTheDocument()
  httpClient.mockResolvedValueOnce({
    json: {
      status: 'done',
      scope: '全部',
      dryRun: true,
      total: 1,
      processed: 1,
    },
  })
  fireEvent.click(screen.getByText('Preview'))
  expect(
    await screen.findByText(/All · Preview · Complete/),
  ).toBeInTheDocument()
  expect(JSON.parse(httpClient.mock.calls[2][1].body)).toMatchObject({
    scope: '全部',
    dryRun: true,
  })
  fireEvent.click(screen.getByText('Edit tags'))
  expect(screen.getByLabelText('Title')).toHaveValue('小雨')
  expect(screen.getByText('Save to organized library')).toBeInTheDocument()
})
