// Workbox assets for the forked player. Cross-platform equivalent of bin/update-workbox.sh.
import { mkdir, copyFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
const ui = fileURLToPath(new URL('./upstream/navidrome/ui/',import.meta.url))
const dest = join(ui,'public/3rdparty/workbox')
await mkdir(dest,{recursive:true})
for (const lib of ['sw','core','strategies','routing','navigation-preload','precaching']) {
  const mod='workbox-'+lib
  const file = mod + (lib==='sw' ? '.js' : '.prod.js')
  await copyFile(join(ui,'node_modules',mod,'build',file),join(dest,file))
}
