const root = document.documentElement
const theme = document.getElementById('theme')
const palette = document.getElementById('palette')
const prefersDark = matchMedia('(prefers-color-scheme:dark)')
function readOption(key, fallback) {
  try { return localStorage.getItem(key) || fallback } catch { return fallback }
}
function saveOption(key, value) {
  try { localStorage.setItem(key, value) } catch {}
}
function useTheme(name) {
  root.dataset.theme = name === 'auto' ? (prefersDark.matches ? 'dark' : 'light') : name
  if (palette) palette.value = name
  theme?.setAttribute('aria-pressed', String(root.dataset.theme === 'dark'))
}
useTheme(readOption('theme', 'auto'))
prefersDark.addEventListener('change', () => useTheme(readOption('theme', 'auto')))
theme?.addEventListener('click', () => {
  useTheme(root.dataset.theme === 'dark' ? 'light' : 'dark')
  saveOption('theme', root.dataset.theme)
})
palette?.addEventListener('change', () => {
  useTheme(palette.value)
  saveOption('theme', palette.value)
})
for (const select of document.querySelectorAll('#size, #typeface')) {
  select.value = readOption(select.id, select.value)
  root.dataset[select.id] = select.value
  select.onchange = () => {
    root.dataset[select.id] = select.value
    saveOption(select.id, select.value)
  }
}
const readingArea = document.querySelector('#reading')
if (readingArea) {
  const progress = document.querySelector('#progress')
  const back = document.querySelector('.to-top')
  const toc = document.querySelector('.toc')
  const wide = matchMedia('(min-width:1260px)')
  function positionToc() {
    if (toc) toc.open = wide.matches
  }
  positionToc()
  wide.addEventListener('change',positionToc)
  const sections = [...readingArea.querySelectorAll('[id^="section-"]')]
  const links = document.querySelectorAll('.toc a')
  function updateReading() {
    const box = readingArea.getBoundingClientRect()
    progress.value = Math.min(1,Math.max(0,(innerHeight - box.top)/Math.max(box.height,1)))
    back.hidden = scrollY < 320
    const current = sections.findLastIndex(el => el.getBoundingClientRect().top <= 80)
    links.forEach((link,i) => link.classList.toggle('current', i === current))
  }
  new ResizeObserver(updateReading).observe(readingArea)
  window.addEventListener('scroll',updateReading,{passive:true})
  window.addEventListener('resize',updateReading)
  const zoom = document.getElementById('zoom')
  const photos=[...readingArea.querySelectorAll('img')].filter(img=>!img.closest('a'))
  let current=0
  const big=zoom.querySelector('img')
  const magnify=zoom.querySelector('[data-photo=zoom]')
  function show(n) {
    current=(n+photos.length)%photos.length
    const img=photos[current]
    big.src=img.currentSrc || img.src
    big.alt=img.alt
    zoom.querySelector('a').href=big.src
    magnify.textContent='放大'
    big.classList.remove('full')
    if (!zoom.open) zoom.showModal()
  }
  for (const [i,img] of photos.entries()){
    img.tabIndex=0
    img.setAttribute('role','button')
    img.setAttribute('aria-label','放大图片 '+(img.alt || i+1))
    img.onclick=()=>show(i)
    img.onkeydown=e=>{ if(['Enter',' '].includes(e.key)){e.preventDefault();show(i)} }
  }
  for(const btn of zoom.querySelectorAll('[data-photo]')){
    const action=btn.dataset.photo
    if(Number(action) && photos.length<2) btn.hidden=true
    btn.onclick=()=>{
      if(action==='close') zoom.close()
      else if(action==='zoom') btn.textContent=big.classList.toggle('full')?'缩小':'放大'
      else show(current+Number(action))
    }
  }
  big.onclick=()=>magnify.click()
  zoom.onkeydown=e=>{
    if(e.key==='ArrowLeft') show(current-1)
    if(e.key==='ArrowRight') show(current+1)
  }
  document.querySelector('#share')?.addEventListener('click',()=>{
    const sheet=document.querySelector('#share-sheet')
    const qr=sheet.querySelector('img')
    qr.src=qr.dataset.src
    sheet.showModal()
  })
  const focus=document.querySelector('#focus-mode')
  focus.onclick=()=>{
    const y=readingArea.getBoundingClientRect().top
    const enabled=root.classList.toggle('immersed')
    focus.textContent=enabled?'退出沉浸':'沉浸阅读'
    focus.setAttribute('aria-pressed',String(enabled))
    if(y<0) window.scrollBy(0,readingArea.getBoundingClientRect().top-y)
  }
  if(toc) toc.addEventListener('click',e=>{
    if(e.target.closest('a')&&!wide.matches) toc.open=false
  })
  const resume=document.querySelector('#resume')
  if(resume){
    const key='position:'+location.pathname+':'+readingArea.dataset.version
    const pos=Number(readOption(key,0))
    if(pos>0 && pos<1 && !location.hash){
      resume.hidden=false
      resume.textContent='继续阅读 '+Math.round(pos*100)+'%'
      resume.onclick=()=>{
        const rect=readingArea.getBoundingClientRect()
        window.scrollBy(0,rect.top+pos*rect.height)
        resume.hidden=true
      }
    }
    let tick
    function remember(){
      const rect=readingArea.getBoundingClientRect()
      if(rect.bottom<=innerHeight+5) saveOption(key,0)
      else if(rect.top<0) saveOption(key,-rect.top/rect.height)
    }
    window.addEventListener('scroll',()=>{clearTimeout(tick);tick=setTimeout(remember,400)},{passive:true})
    window.addEventListener('pagehide',remember)
  }
}
for (const pre of document.querySelectorAll('#reading pre')) {
  const code=pre.querySelector('code')
  const source=pre.textContent
  const toolbar=document.createElement('div')
  toolbar.className='code-tools'
  const name=document.createElement('span')
  const lines=source.trimEnd().split('\n').length
  name.textContent=(code?.className.replace('language-','') || 'text')+' · '+lines+' 行'
  const gutter=document.createElement('span')
  gutter.className='numbers'
  gutter.setAttribute('aria-hidden','true')
  gutter.textContent=Array.from({length:lines},(_,i)=>i+1).join('\n')
  pre.prepend(gutter)
  const btn=document.createElement('button')
  btn.textContent='复制代码'
  btn.onclick=async()=>{
    try {await navigator.clipboard.writeText(source);btn.textContent='已复制'}
    catch {btn.textContent='请手动复制'}
    setTimeout(()=>btn.textContent='复制代码',2000)
  }
  toolbar.append(name,btn)
  if(lines>16){
    const expand=document.createElement('button')
    expand.textContent='展开'
    pre.classList.add('folded')
    expand.onclick=()=>expand.textContent=pre.classList.toggle('folded')?'展开':'收起'
    toolbar.append(expand)
  }
  pre.before(toolbar)
}
