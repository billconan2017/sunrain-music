// SPDX-License-Identifier: GPL-3.0-only
// Original vector artwork. Keep all four scene covers entirely local and
// independent of any performer photo or album artwork in the library.
const many=(n,fn)=>Array.from({length:n},(_,i)=>fn(i)).join('')
const near=(n)=>Math.round(n*10)/10
const stars=(n,seed=0)=>many(n,i=>{
  const x=190+(i*91+seed)%316,y=(i*i*7+23*i+seed)%111
  return i%7?`<circle cx="${x}" cy="${y}" r="${i%3*.45+.65}" opacity=".62"/>`:
    `<path d="M${x} ${y-6}l1.3 4.7 4.7 1.3-4.7 1.3L${x} ${y+6}l-1.3-4.7-4.7-1.3 4.7-1.3Z"/>`
})
const gradient=(id,a,b,horizontal=false)=>`<linearGradient id="${id}" x2="${horizontal?1:0}" y2="${horizontal?0:1}"><stop stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient>`
function daily(){
  return `
    <defs>
      ${gradient('sky','#c64e45','#ffbd64')}
      ${gradient('sun','#fff2aa','#ffc673')}
      ${gradient('peak','#8a3032','#552a35')}
    </defs>
    <path fill="url(#sky)" d="M0 0h500v200H0z"/>
    <circle cx="301" cy="89" r="103" fill="#ffbd69" opacity=".18"/>
    <circle cx="301" cy="89" r="79" fill="#ffcd72" opacity=".3"/>
    <circle cx="301" cy="89" r="63" fill="url(#sun)"/>
    <g fill="#ffdb8f" opacity=".8"><path d="M186 43h89l-28 3h-63zm90 20h48l-18 3h-34zm92-29h56l-18 3h-42zM414 51h96v3h-95z"/></g>
    <path fill="#e9844a" d="m80 116 90-36 39 14 29-8 28 12 44-27 48 27 29-21 29 4 61-37 23 4v114H80z"/>
    <path fill="#b65538" d="m0 140 131-58 58 30 31-17 65 27 35-14 41 16 66-30 73-21v127H0z"/>
    <path fill="url(#peak)" d="m0 81 120 12 50-9 69 43 23 3 43 36 117-58 78-3v95H0z"/>
    <g transform="translate(389 128) rotate(-19)">
      <circle r="102" fill="#512633" stroke="#ffc27c" stroke-width="2"/>
      <circle r="99" fill="#19161f"/>
      ${many(19,i=>`<circle r="${45+i*2.8}" fill="none" stroke="#864b4d" stroke-width="${i%4===0?1.35:.6}" opacity=".8"/>`)}
      <path fill="#f5aa81" opacity=".2" d="M0 0-64-74A98 98 0 0 1-19-96ZM0 0l64 74A98 98 0 0 1 19 96Z"/>
      <path fill="#fff3d3" opacity=".24" d="M0 0-59-78l13-8ZM0 0l59 78-13 8Z"/>
      <circle r="40" fill="#ef6041"/><circle r="36" fill="none" stroke="#ffb85a" stroke-width="2"/>
      <path fill="#ffc263" d="M-35 0a35 35 0 0 1 70 0Z"/><circle r="15" fill="#fbe4a2"/><circle r="6" fill="#17121a"/>
    </g>
    <g fill="none" stroke="#4a222e" stroke-width="3.3" stroke-linecap="round"><path d="M241 47q9-2 14 6 2-9 11-11m4-12q6 0 8 4 4-7 9-6m-16 30q5-1 8 3 2-5 7-6"/></g>
    <path d="M0 107 130 92l53 22 44 36 103 50H0zm425 93 75-62v62Z" fill="#351e2a"/>
    <g fill="#ffe19c">${stars(9,15)}</g>`
}
function car(){
  return `
    <defs>
      ${gradient('sky','#171659','#af59e3')}
      ${gradient('sun','#ffe0bb','#ff5d9b')}
      ${gradient('street','#462282','#151142')}
      ${gradient('paint','#9890ff','#534ce6')}
    </defs>
    <path fill="url(#sky)" d="M0 0h500v200H0z"/>
    <g fill="#c0f6ff">${stars(31,9)}</g>
    <circle cx="337" cy="73" r="68" fill="#ea84ff" opacity=".19"/>
    <circle cx="337" cy="73" r="52" fill="url(#sun)"/>
    ${many(7,i=>`<path d="M280 ${61+i*8}h110" stroke="#8848b9" stroke-width="${1+.55*i}"/>`)}
    <path fill="#543490" d="m166 85 45-15 65 14 18-8 50 16 31-23 18 7 39-14 78-29v94H166z"/>
    ${many(20,i=>{
      const x=154+18*i,h=12+(13*i+17*i*i)%70
      const height=x>282&&x<359?h*.41:h
      return `<g transform="translate(${x} ${112-height})"><rect width="21" height="${height+1}" fill="${i%2?'#281966':'#171547'}"/><path d="M0 0h21v${height}" fill="none" stroke="${i%3?'#aa6cff':'#76ddff'}" stroke-width="1.7"/>${many(Math.floor(height/9),j=>`<path d="M4 ${5+9*j}h4m4 0h5" stroke="${(j+i)%4?'#7442bb':'#ff98d5'}" stroke-width="2"/>`)}</g>`
    })}
    <path fill="url(#street)" d="M0 107h500v93H0z"/>
    <path fill="#13143c" d="m295 106-134 94h339l-139-94Z"/>
    <path fill="#ed53dd" d="m303 106-139 94h-24zm60 0 137 63v16Z"/>
    <path fill="#62ecff" d="m300 106-154 78-70 16h20zm64 0 136 39v11Z"/>
    <path fill="#e6bbff" d="m319 110-12 25-4 1zm-20 33-24 57h-14zm62-6 51 63h-18z"/>
    <path fill="#fd2ea1" opacity=".44" d="m337 157-57 43h37l34-41zm69 1 54 42h37l-77-43Z"/>
    <g transform="translate(306,100)">
      <ellipse cx="72" cy="71" rx="83" ry="8" fill="#0a082a"/>
      <rect x="12" y="46" width="22" height="28" rx="6" fill="#0d0b25"/><rect x="111" y="46" width="22" height="28" rx="6" fill="#0d0b25"/>
      <path d="M5 46 14 29l12-2L43 7q27-7 58 0l17 20 14 2 8 17-4 18H9Z" fill="url(#paint)" stroke="#a0bcff" stroke-width="2.3"/>
      <path d="m32 27 14-17q23-5 51 0l14 17Z" fill="#171142"/>
      <path d="M49 11h14L47 25H37Zm31-1h6L69 26h-6Z" fill="#655cde"/>
      <path d="M10 39h125l-5 16H16Z" fill="#170d39"/>
      <path d="M15 43h36l4 8H19Zm114 0H93l-4 8h36Z" fill="#ff3684"/>
      <path d="M18 45h31m77 0H95" fill="none" stroke="#ffc6e0" stroke-width="3"/>
      <path d="M17 60h112l-19 9H33Z" fill="#241449"/>
      <rect x="62" y="47" width="20" height="9" rx="2" fill="#a7f4fb"/>
      <path d="M10 31h123" stroke="#20104e" stroke-width="5"/>
    </g>`
}
function instrumental(){
  return `
    <defs>${gradient('sky','#0e453f','#96d3a5')}${gradient('keys','#b7d9c7','#ffefcf')}</defs>
    <path fill="url(#sky)" d="M0 0h500v200H0z"/>
    <g fill="#fef6c3">${stars(29,3)}</g>
    <circle fill="#cff4b1" opacity=".14" cx="340" cy="62" r="77"/>
    <circle fill="#fefccb" opacity=".18" cx="340" cy="62" r="56"/>
    <circle fill="#fff5ca" cx="340" cy="62" r="40"/>
    <path d="M100 149 264 77l60 23 58-49 87 31 31-4v122H100Z" fill="#4e9680"/>
    <path d="M266 78 319 97l33-20-27 31Zm95-5 20-22 33 12-20 2-12-5Z" fill="#91bd94"/>
    ${['#277664','#175245','#0b3635'].map((color,j)=>`<g fill="${color}">${many(28,i=>{
      const x=135+i*14
      const height=16+((i*i*121+j*113)%40)+Math.max(0,(Math.abs(x-326)-24)*.59)
      return `<path transform="translate(${x} ${146+j*29}) scale(${near(.67+height/180)} ${near(height/100)})" d="M0-100-10-64-5-66-16-42-9-44-24-12-14-15-29 10H29L14-15 24-12 9-44 16-42 5-66 10-64Z"/>`
    })}</g>`).join('')}
    <g fill="#fff5ba">${stars(12,41)}</g>
    <g transform="translate(234 168) rotate(-17)">
      <rect x="-10" y="-6" width="314" height="77" fill="#051e1d" rx="5"/>
      ${many(17,i=>`<rect x="${i*18}" width="16.4" height="62" rx="2" fill="url(#keys)"/>`)}
      ${many(16,i=>[2,6].includes(i%7)?'':`<rect x="${12+i*18}" width="10" height="39" rx="2" fill="#091f20"/><path stroke="#407062" d="M${14+i*18} 3v31h6"/>`)}
    </g>`
}
function youth(){
  return `
    <defs>${gradient('sky','#902b60','#f48382')}${gradient('shell','#ffd65c','#fe9942')}${gradient('window','#48213d','#2a1e36')}</defs>
    <path fill="url(#sky)" d="M0 0h500v200H0z"/>
    <circle cx="375" cy="85" r="142" fill="#ff9a9b" opacity=".52"/>
    <circle cx="395" cy="100" r="114" fill="#fd9b66"/>
    <g fill="#ffdfa6">${stars(20,14)}</g>
    <path fill="none" stroke="#351732" stroke-width="6" d="M394 195C392 135 499 168 492 90S411 14 408 48s70-2 25-57M419 154q49 18 49 69M238 13q-58 89 38 135"/>
    <g transform="translate(235 14) rotate(24)">
      <rect x="-8" y="-26" width="15" height="34" rx="4" fill="#351732"/><rect x="-11" y="-13" width="21" height="10" rx="2" fill="#feab52"/>
    </g>
    <g transform="translate(352 105) rotate(15)">
      <rect x="-96" y="-64" width="195" height="139" rx="14" fill="#49203b"/>
      <rect x="-89" y="-76" width="190" height="138" rx="12" fill="url(#shell)" stroke="#4e2338" stroke-width="3"/>
      ${many(4,i=>`<rect x="${i*24-58}" y="-82" width="20" height="7" rx="2" fill="${i===0?'#df3f40':'#442337'}"/>`)}
      <rect x="-77" y="-64" width="166" height="113" rx="8" fill="#fff4cf" stroke="#4d2338" stroke-width="3"/>
      <path d="M-75-44H87v52H-75Z" fill="#f95d77"/>
      <path d="M-75-40H87m-162 6H87" stroke="#ffd56a" stroke-width="4"/>
      <rect x="-61" y="-29" width="134" height="43" rx="21.5" fill="url(#window)"/>
      ${[0,1].map(i=>`<g transform="translate(${i*88-38} -8)"><circle r="16" fill="#fff3ce"/><circle r="10" fill="#41253e"/><circle r="8" fill="none" stroke="#fff3ce" stroke-width="5" stroke-dasharray="3 5"/></g>`).join('')}
      <rect x="-16" y="-14" width="45" height="12" rx="2" fill="#ffab74"/>
      <path d="M-47 49l10-23h84l11 23Z" fill="#e88d59" stroke="#4d2338" stroke-width="2"/>
      <circle cx="-22" cy="39" r="4" fill="#50273e"/><circle cx="33" cy="39" r="4" fill="#50273e"/>
      ${many(4,i=>`<circle cx="${i%2?80:-67}" cy="${i<2?-54:38}" r="3" fill="#48263d"/>`)}
      <path d="M-80 69h146" stroke="#ac4261" stroke-width="4"/>
    </g>
    <g fill="#fff4ca"><path d="m449 97 4 12 12 4-12 4-4 12-4-12-12-4 12-4ZM267 147l4 11 11 4-11 4-4 11-4-11-11-4 11-4Z"/></g>`
}

function brass(){
  return `<defs>${gradient('sky','#144446','#b6c588')}${gradient('bell','#fef1aa','#b86624')}${gradient('rim','#a35820','#ffdfa0')}</defs>
  <path fill="url(#sky)" d="M0 0h500v200H0z"/>
  <circle cx="385" cy="75" r="68" fill="#dfefab" opacity=".18"/>
  <circle cx="385" cy="75" r="50" fill="#feefb8"/>
  <g fill="#f9efb8">${stars(19,37)}</g>
  <path fill="#699778" d="m120 122 106-77 69 43 37-21 60 41 108-56v148H120z"/>
  <path fill="#386e5c" d="m140 117 44-25 61 28 61-33 70 42 64-15 60-47v133H140z"/>
  <path fill="#163c37" d="m130 164 95-49 85 32 53-10 42 15 95-28v76H130z"/>
  <g transform="translate(373 107) rotate(-22)" stroke-linecap="round">
   <path d="M37-14h-90c-41 0-41 50 0 50h69c26 0 26-29 0-29h-130" fill="none" stroke="#5c3825" stroke-width="17"/>
   <path d="M37-14h-90c-41 0-41 50 0 50h69c26 0 26-29 0-29h-130" fill="none" stroke="#dc973c" stroke-width="13"/>
   <path d="M37-16h-90c-41 0-41 50 0 50h69c26 0 26-29 0-29h-130" fill="none" stroke="#fff4ae" stroke-width="3"/>
   <path d="M-92 1v12l-18 3V-2z" fill="#f8cf72" stroke="#663e25" stroke-width="2"/>
   ${many(3,i=>`<g transform="translate(${-48+i*19})"><path d="M0-32V43" stroke="#573327" stroke-width="16"/><path d="M0-32V43" stroke="#e99837" stroke-width="12"/><path d="M-2-33v74" stroke="#ffe8a2" stroke-width="4"/><path d="M0-41v7" stroke="#ffd96c" stroke-width="5"/><path d="M-6-41H6" stroke="#ffe9a8" stroke-width="6"/></g>`)}
   <path d="M6-24Q66-24 87-73V42Q59-6 6-5Z" fill="url(#bell)" stroke="#774629" stroke-width="2"/>
   <path d="M15-20q46-1 66-33l-1 14q-22 18-65 19" fill="#fff6c7"/>
   <ellipse cx="87" cy="-15" rx="19" ry="58" fill="url(#rim)" stroke="#ffefad" stroke-width="5"/>
   <ellipse cx="86" cy="-14" rx="9" ry="39" fill="#864323"/>
  </g>`
}
function run(){
  return `<defs>${gradient('sky','#253792','#ff8297')}${gradient('sun','#ffffb4','#ff876f')}</defs>
  <path fill="url(#sky)" d="M0 0h500v200H0z"/>
  <g fill="#dceeff">${stars(22,8)}</g>
  <circle fill="#ffa5d5" opacity=".15" cx="390" cy="91" r="94"/>
  <circle fill="url(#sun)" cx="390" cy="91" r="70"/>
  <path d="m160 95 23-8 43 19 47-16 60 24 112-17 55-24v127H160Z" fill="#804b9c"/>
  <path d="m80 141 130-43 85 35 60-15 83 3 62-10v89H80Z" fill="#372678"/>
  <path d="M0 149h500v51H0z" fill="#24164a"/>
  <path d="M0 160h500M220 183h280" stroke="#d580ae" stroke-width="2"/>
  <g transform="translate(379 90)" stroke-linecap="round">
   <ellipse cx="-21" cy="80" rx="89" ry="4" fill="#0e113c"/>
   <path d="M-13 13l-22 26-40-10M8-22l19 25 26-13" fill="none" stroke="#3b2673" stroke-width="13" stroke-linejoin="round"/>
   <path d="m-11 14 36 4-8 47" fill="none" stroke="#161238" stroke-width="17" stroke-linejoin="round"/>
   <path d="M-8 4q-12 9-20 22l17 10 9-14 16 6L26 7Z" fill="#181239"/>
   <path d="M-20 1q11-23 28-34 11-4 16 6L0 10Z" fill="#28d8d0" stroke="#1c2460" stroke-width="2"/>
   <path d="M9-33Q-10-31-14-10L-39-8" fill="none" stroke="#181239" stroke-width="12"/>
   <circle cx="24" cy="-46" r="13" fill="#181239"/>
   <path d="m17-41-7 10 11 4 8-14M10 60l15 2-1 5 15 8q1 4-6 4H9ZM-69 24l-8 12-7-8-8 9q-6-1-2-9l9-17Z" fill="#181239"/>
   <path d="M7 79h32M-94 33l10-22" stroke="#6af8e2" stroke-width="3.5"/>
   <path d="M-104-23h39M-116 0h60M-95 9h16" stroke="#ffc4c9" stroke-width="3"/>
  </g>`
}
function sing(){
  return `<defs>${gradient('sky','#352461','#a761a4')}${gradient('mic','#fff6d9','#f19084')}${gradient('grip','#ffcb8c','#da5266',true)}</defs>
  <path fill="url(#sky)" d="M0 0h500v200H0z"/>
  <circle fill="#e398d8" opacity=".2" cx="370" cy="103" r="141"/>
  <circle fill="#c579c1" opacity=".5" cx="370" cy="103" r="107"/>
  <g fill="#ffe8eb">${stars(26,21)}</g>
  <g stroke="#fcc0cb" stroke-width="5" stroke-linecap="round">${many(33,i=>{
   const h=Math.abs(Math.sin(i*1.2)*Math.cos(i*.39))*40+3
   return `<path d="M${207+i*9} ${100-h}v${h*2}"/>`
  })}</g>
  <path d="M316 157q-35 29 30 34c67 4 64-59 160-38" fill="none" stroke="#261644" stroke-width="9"/>
  <g transform="translate(389 78) rotate(42)" stroke="#281544" stroke-width="4">
   <path d="m-28 15 15 98h26l15-98Z" fill="url(#grip)"/>
   <path d="M-11 40l6 59" stroke="#fff5c5" stroke-width="5"/>
   <path d="M-16 114h32l-2 8h-28Z" fill="#362255"/>
   <rect x="4" y="51" width="8" height="19" rx="4" fill="#ffecbd"/>
   <circle r="48" fill="url(#mic)"/>
   <g fill="#9d596d" stroke="none">${many(6,j=>many(7,i=>Math.hypot(i-3,j-2.5)>3.4?'':`<circle cx="${(i-3)*11+(j%2)*5}" cy="${j*11-28}" r="3.2"/>`))}</g>
   <rect x="-52" y="-6" width="104" height="12" rx="6" fill="#df546f"/>
  </g>`
}
const themes={daily:[daily,'#5e2524'],car:[car,'#211447'],instrumental:[instrumental,'#09342e'],youth:[youth,'#651f47'],
  military:[brass,'#123730'],running:[run,'#282059'],synced:[sing,'#361c51']}
Object.assign(themes,{red:themes.daily,classic:themes.daily,era70:themes.daily,era80:themes.daily,
  era90:themes.youth,era00:themes.car,pop:themes.youth,youth:themes.youth,recent:themes.youth,
  short:themes.synced,featured:themes.synced,folk:themes.instrumental,hokkien:themes.instrumental,
  instrumental:themes.instrumental,soundtrack:themes.synced,acg:themes.car,kids:themes.youth,
  dance:themes.car})
let count=0
export function sceneArt(id){
  const [draw,tone]=Object.hasOwn(themes,id)?themes[id]:themes.daily
  const prefix='srscene'+(++count)+'-'
  const art=draw().replaceAll('id="','id="'+prefix).replaceAll('url(#','url(#'+prefix)
  return `<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" aria-hidden="true" viewBox="0 0 500 200" preserveAspectRatio="xMidYMid slice" fill="none" stroke="none">
    ${art}
    <defs><linearGradient id="${prefix}shade"><stop stop-color="${tone}"/><stop offset=".29" stop-color="${tone}" stop-opacity=".96"/><stop offset=".46" stop-color="${tone}" stop-opacity=".75"/><stop offset=".67" stop-color="${tone}" stop-opacity="0"/></linearGradient></defs>
    <path fill="url(#${prefix}shade)" d="M0 0h500v200H0z"/>
  </svg>`
}
