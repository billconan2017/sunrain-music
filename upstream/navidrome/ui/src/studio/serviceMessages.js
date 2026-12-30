// The service returns Chinese text, sometimes combining several reasons.
// Translate recognized service fragments, leaving provider names and unknown details intact.
const messages = {
  '整理服务没有返回有效数据。': 'The tag service returned an invalid response.',
  '登录已过期，请重新登录。': 'Your session expired. Sign in again.',
  '仅管理员可整理曲目。': 'Only administrators can organize tracks.',
  '无法连接整理服务，请稍后重试。':
    'Cannot reach the tag service. Try again later.',
  请先登录: 'Please sign in first.',
  请从本机音乐管理页面打开: 'Open this from the local music library.',
  登录已过期: 'Your session expired.',
  仅管理员可整理歌曲: 'Only administrators can organize tracks.',
  此操作仅限管理员: 'Only administrators can do this.',
  '播放端尚未就绪，请稍后刷新': 'The player is starting. Refresh in a moment.',
  '需要 JSON': 'A JSON request is required.',
  '请使用 JSON 提交': 'Submit the request as JSON.',
  标签格式不正确: 'Invalid tag format.',
  标签长度或格式无效: 'Invalid tag length or format.',
  '正在检查曲库或运行批量任务，请稍后导入':
    'A library scan or batch is in progress. Try importing later.',
  '正在检查曲库或运行批量任务，请稍后保存':
    'A library scan or batch is in progress. Try saving later.',
  '整理方式已变化，请刷新页面再确认':
    'The save mode changed. Reload the page and review the changes again.',
  '文件无法读写，请确认原曲目录权限和磁盘空间':
    'File access failed. Check source folder permissions and free disk space.',
  '已更新原曲标签，扫描后即可显示。':
    'Original tags updated. Changes will appear after the next scan. ',
  '标签没有变化，原文件保持不变':
    'No tags changed. The original file was left untouched.',
  请等待曲库扫描和声音比对完成:
    'Wait for the library scan and audio comparison to finish.',
  '仍有整理副本，请先完成迁移':
    'An organized copy still exists. Finish migration first.',
  '服务已重启，请重新确认整理选项。':
    'The service restarted. Confirm your options again.',
  '已保存副本，扫描后播放器只展示整理后的版本。':
    'Copy saved. Only the organized version will appear after the next scan. ',
  '已补封面。': 'Cover art added.',
  '已补歌词。': 'Lyrics added.',
  '曲目不存在，请刷新列表': 'Track not found. Refresh the list.',
  '已整理或目标同名，未覆盖任何文件':
    'Already organized or a file with this name exists. No files were overwritten.',
  '文件无法读写，请确认测试目录和磁盘空间':
    'File access failed. Check the destination folder and free disk space.',
  '文件无法读写，请确认整理目录和磁盘空间':
    'File access failed. Check the destination folder and free disk space.',
  '本次操作未完成，请检查文件格式':
    'Could not complete the operation. Check the file format.',
  等待曲库就绪后续跑: 'Waiting for the library to be ready before resuming.',
  '服务已重启。重新发起时会跳过已完成的副本。':
    'The service restarted. A new batch will skip existing copies.',
  请选择曲库: 'Select a library.',
  请明确选择整理选项: 'Choose the batch options.',
  请至少选择一项: 'Select at least one item.',
  '请等待当前任务完成，或先取消':
    'Wait for the current batch to finish or cancel it first.',
  '正在进行曲库扫描或声音比对，请完成后再执行。':
    'Wait for the scan or audio comparison to finish before starting.',
  '等待当前操作结束，不再处理下一首。':
    'Finishing the current operation. No further tracks will be processed.',
  歌手或歌名需确认: 'Check the artist or title',
  没有可补充的数据: 'No additional metadata found',
  已写回: 'Updated',
  标签没有变化: 'No tags changed',
  '未完成，请检查文件': 'Could not finish. Check the file.',
  '已取消，已写回的歌曲保留更改。':
    'Batch canceled. Completed edits were kept.',
  '整理完成。已通过复核的更改写入原文件，未匹配或无变化的项目已跳过。':
    'Complete. Verified changes were saved to the original files. Tracks with no matches or no changes were skipped.',
  '任务已中止，请检查存储空间和文件状态。已写回的歌曲保留更改。':
    'Batch stopped. Check free space and file status. Completed edits were kept.',
  已导入: 'Imported',
  原始标签: 'Original tags',
  同名目标已存在: 'A file with this name already exists',
  '未导入，请检查文件': 'Not imported. Check the file.',
  '已取消，完成的副本保留。': 'Batch canceled. Completed copies were kept.',
  '预览完成，未提交查询或写入歌曲。实际命中数取决于来源和版本匹配。':
    'Preview complete. No online searches or track changes were made. Results depend on the provider and release match.',
  '已完成。已有版本、同名副本和未匹配项目不会被覆盖。':
    'Complete. Existing versions, same-name copies and unmatched items were left unchanged.',
  '任务已中止，请检查存储空间和文件状态。原文件未修改。':
    'Batch stopped. Check free space and file status. Original files were unchanged.',
  '曲名、歌手、专辑或时长无效，已跳过':
    'Skipped due to invalid title, artist, album or duration',
  '多个发行版本均符合条件，跳过自动选版':
    'Multiple releases match. None selected automatically.',
  查询暂时不可用: 'search temporarily unavailable',
  '没有唯一匹配的发行版本，保留原标签':
    'No unique release match. Original tags kept.',
  封面服务暂不可用或图片无效:
    'The cover service is unavailable or the image is invalid.',
  未找到可核实的专辑封面: 'No verified album cover found',
  未找到匹配版本的歌词: 'No lyrics found for this version',
  本地同一录音: 'Local copy of this recording',
  '本地同歌手、同专辑': 'Local match for this artist and album',
  '版本不明确、串烧或标签不全，跳过网络查询':
    'Online search skipped for an unclear release, medley or incomplete tags.',
  本地线索与曲库时长复核: 'Local metadata and duration verified',
  候选歌手或曲名未通过在线复核:
    'The suggested artist or title could not be verified online.',
  '文件已变化，请稍后刷新': 'The file changed. Refresh the list.',
  此格式仅支持播放: 'This format supports playback only.',
  整理目录空间不足: 'Not enough free space in the organized library.',
  原曲目录空间不足: 'Not enough free space on the source drive.',
  音频格式或标签边界不明确:
    'Could not verify the audio format or tag boundaries.',
  音频格式不明确: 'Could not verify the audio format.',
  音频内容复核失败: 'Audio data verification failed.',
  '原曲标签已变化，请重新扫描': 'Source tags changed. Rescan the library.',
  音频时长复核失败: 'Audio duration verification failed.',
  曲目总数复核失败: 'Track count verification failed.',
  '标签复核失败：': 'Tag verification failed for ',
  '原有标签复核失败：': 'Original tag verification failed for ',
  '原有标签、封面或歌词复核失败':
    'Could not verify existing tags, cover art or lyrics.',
  新文件未继承原目录权限:
    'The new file did not inherit source folder permissions.',
  无法保留原有文件权限或扩展属性:
    'Could not preserve permissions or extended file attributes.',
  '仅支持可确认格式的 MP3 和 FLAC':
    'Only verified MP3 and FLAC files are supported.',
  源文件不能是链接: 'Source files must not be links.',
  歌曲正在由其他任务处理: 'Another task is processing this track.',
  原文件已变化或存在硬链接: 'The original file changed or has hard links.',
  复核期间文件已变化: 'The file changed during verification.',
  待写入文件已变化: 'The staged file changed before saving.',
  '文件已变化，请刷新后重试': 'The file changed. Refresh and try again.',
  封面或歌词复核失败: 'Cover art or lyrics verification failed.',
  '校验失败，未发布副本': 'Verification failed. No copy was published.',
  '写入后的标签校验失败：': 'Tag verification failed for ',
  目录不可用: 'Directory unavailable.',
  字段格式错误: 'Invalid field format.',
  字段含无效字符或过长: 'A field is too long or contains invalid characters.',
  年份需要四位数字: 'Enter a four-digit year.',
  无效曲序: 'Invalid track number.',
  '、': ', ',
}

const pattern = new RegExp(
  Object.keys(messages)
    .sort((a, b) => b.length - a.length)
    .join('|'),
  'g',
)

export const translateMessage = (text) =>
  text.replace(pattern, (part) => messages[part]).trim()

export function translateNote(text) {
  // Notes start with the original track title, which may itself contain " · ".
  const imported = Math.max(
    text.lastIndexOf(' · 已导入 · '),
    text.lastIndexOf(' · 已写回 · '),
  )
  const pos = imported < 0 ? text.lastIndexOf(' · ') : imported
  if (pos < 0) return translateMessage(text)
  return text.slice(0, pos + 3) + translateMessage(text.slice(pos + 3))
}
