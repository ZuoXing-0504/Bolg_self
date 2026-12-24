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
  zoom.onclick = () => zoom.close()
  for (const image of readingArea.querySelectorAll('img')) {
    if (image.closest('a')) continue
    image.tabIndex = 0
    image.setAttribute('role','button')
    image.setAttribute('aria-label', '放大图片 ' + image.alt)
    image.onclick = () => {
      const big = zoom.querySelector('img')
      big.src = image.currentSrc || image.src
      big.alt = image.alt
      zoom.showModal()
    }
    image.onkeydown = e => {
      if (['Enter',' '].includes(e.key)) { e.preventDefault(); image.click() }
    }
  }
}
for (const pre of document.querySelectorAll('#reading pre')) {
  const btn = document.createElement('button')
  btn.textContent = '复制代码'
  btn.className = 'copy-code'
  pre.before(btn)
  btn.onclick = async () => {
    try { await navigator.clipboard.writeText(pre.innerText); btn.textContent = '已复制' }
    catch { btn.textContent = '请手动复制' }
    setTimeout(() => btn.textContent = '复制代码', 2000)
  }
}
