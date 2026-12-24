const root = document.documentElement
const theme = document.getElementById('theme')
function useTheme(name) {
  root.dataset.theme = name
  theme?.setAttribute('aria-pressed', String(name === 'dark'))
}
useTheme(localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme:dark)').matches ? 'dark' : 'light'))
theme?.addEventListener('click', () => {
  useTheme(root.dataset.theme === 'dark' ? 'light' : 'dark')
  localStorage.setItem('theme', root.dataset.theme)
})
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
