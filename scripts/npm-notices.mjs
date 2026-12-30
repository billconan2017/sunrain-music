import fs from 'node:fs'
import { join } from 'node:path'
const root='/notices'
fs.mkdirSync(root,{recursive:true})
const manifest=JSON.parse(fs.readFileSync('package-lock.json','utf8'))
const entries=[]
for (const key of Object.keys(manifest.packages)) {
  if (!key || !fs.existsSync(join(key,'package.json'))) continue
  const {name,version,license,repository}=JSON.parse(fs.readFileSync(join(key,'package.json'),'utf8'))
  const dest=join(root,key)
  fs.mkdirSync(dest,{recursive:true})
  const files=fs.readdirSync(key).filter(f=>/^(licen[cs]e|notice|copying|copyright|authors)([.-]|$)/i.test(f)&&fs.lstatSync(join(key,f)).isFile())
  for(const f of files)fs.copyFileSync(join(key,f),join(dest,f))
  entries.push({name,version,license,repository,files,path:key})
}
fs.writeFileSync(join(root,'index.json'),JSON.stringify(entries,null,2))
