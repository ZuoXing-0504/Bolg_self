const file = document.querySelector('#file')
const body = document.querySelector('textarea[name=body]')
document.querySelector('.danger')?.addEventListener('click', e => {
  if (!confirm('将这篇文章移入回收站？')) e.preventDefault()
})
file?.addEventListener('change', async () => {
  if (!file.files.length) return
  const data = new FormData()
  data.append('csrf', file.form.elements.csrf.value)
  data.append('image', file.files[0])
  const buttons = file.form.querySelectorAll('button')
  buttons.forEach(b => b.disabled = true)
  try {
    const result = await fetch('/upload', {method: 'POST', body: data})
    if (!result.ok) throw Error()
    const image = await result.json()
    body.setRangeText('\n![](' + image.url + ')\n', body.selectionStart, body.selectionEnd, 'end')
    body.dispatchEvent(new Event('input', {bubbles:true}))
    body.focus()
  } catch {
    alert('上传失败，请检查文件类型、大小及连接。')
  } finally {
    file.value = ''
    buttons.forEach(b => b.disabled = false)
  }
})

const writer = document.querySelector('#writer')
if (writer) {
  const saved = document.querySelector('#saved')
  const preview = document.querySelector('#preview')
  const cacheKey = 'folio-write-' + writer.elements.workspace.value
  const fields = ['title','body','summary','cover','category','due','pinned','tags'].filter(k => writer.elements[k])
  try {
    const cached = JSON.parse(sessionStorage.getItem(cacheKey))
    if (cached && confirm('恢复此窗口尚未同步的草稿吗？')) {
      fields.forEach(key => {
        if (key in cached) writer.elements[key][key === 'pinned' ? 'checked' : 'value'] = cached[key]
      })
    }
  } catch {}
  const cover = writer.elements.cover.value
  if (cover.startsWith('/media/')) document.getElementById('cover-preview').src = cover
  else document.getElementById('cover-preview').src = '/static/' + cover + '.webp'
  let timer, dirty = false, generation = 0, saving = Promise.resolve()
  const send = async path => {
    const response = await fetch(path, {method:'POST',body:new FormData(writer)})
    if (!response.ok) throw Error()
    return response.json()
  }
  async function render() {
    if (preview.hidden) return
    const current = generation
    try {
      const result = await send('/write/preview')
      if (current === generation) preview.innerHTML = result.html
    } catch { preview.textContent = '预览失败，请重试。' }
  }
  document.querySelector('#toggle-preview').onclick = e => {
    preview.hidden = !preview.hidden
    e.target.textContent = preview.hidden ? '实时预览' : '关闭预览'
    render()
  }
  writer.addEventListener('input', () => {
    dirty = true
    try { sessionStorage.setItem(cacheKey, JSON.stringify(Object.fromEntries(
      fields.map(key => [key,writer.elements[key][key === 'pinned' ? 'checked' : 'value']])))) } catch {}
    const current = ++generation
    clearTimeout(timer)
    saved.textContent = '正在编辑…'
    timer = setTimeout(() => {
      render()
      saving = saving.then(async () => {
        if (current !== generation) return
        try {
          await send('/write/autosave/' + writer.dataset.slot)
          if (current === generation) {
            dirty = false
            sessionStorage.removeItem(cacheKey)
            saved.textContent = '已自动保存 · ' + new Date().toLocaleTimeString()
          }
        } catch { saved.textContent = '自动保存失败，请手动保存' }
      })
    }, 650)
  })
  window.addEventListener('beforeunload', e => {
    if (dirty) { e.preventDefault(); e.returnValue = true }
  })
  writer.addEventListener('submit', async e => {
    e.preventDefault()
    if (e.submitter?.value === 'schedule') {
      const value = writer.elements.due.value
      if (!value || Date.parse(value + '+08:00') <= Date.now()) {
        alert('请先选择将来的发布时间（北京时间）。')
        writer.elements.due.focus()
        return
      }
    }
    clearTimeout(timer)
    generation++
    await saving
    const action = document.createElement('input')
    action.type = 'hidden'
    action.name = 'action'
    action.value = e.submitter?.value || 'draft'
    writer.append(action)
    dirty = false
    writer.submit()
  })
}
