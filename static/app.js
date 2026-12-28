const file = document.querySelector('#file')
const body = document.querySelector('textarea[name=body]')
document.querySelector('.danger')?.addEventListener('click', e => {
  if (!confirm('将这篇文章移入回收站？')) e.preventDefault()
})
async function insertPhoto(photo) {
  if (!photo) return
  const data = new FormData()
  data.append('csrf', file.form.elements.csrf.value)
  data.append('image', photo)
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
}
file?.addEventListener('change',()=>insertPhoto(file.files[0]))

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
  function autosave(delay=650) {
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
    }, delay)
  }
  writer.addEventListener('input',()=>autosave())
  const count=document.querySelector('#word-count')
  const recount=()=>count.textContent=body.value.replace(/\s/g,'').length+' 字'
  body.addEventListener('input',recount)
  recount()
  for(const type of ['drop','paste','dragover']) body.addEventListener(type,e=>{
    const source=e.dataTransfer||e.clipboardData
    if (!source?.types.includes('Files')) return
    e.preventDefault()
    if(type!=='dragover') insertPhoto(source.files[0])
  })
  const space=document.querySelector('.edit-space')
  function fullscreen(){
    space.classList.toggle('expanded')
    space.querySelector('[data-tool=full]').textContent=space.classList.contains('expanded')?'退出全屏':'全屏'
  }
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape' && space.classList.contains('expanded')) fullscreen()
    if((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='s'){e.preventDefault();autosave(0)}
  })
  document.querySelectorAll('[data-tool]').forEach(btn=>btn.onclick=()=>{
    const key=btn.dataset.tool
    if(key==='image')return file.click()
    if(key==='full')return fullscreen()
    const t=body.value.slice(body.selectionStart,body.selectionEnd)||'文字'
    const block={heading:'\n## '+t+'\n',bold:'**'+t+'**',link:'['+t+'](https://)',
      table:'\n| 标题 | 标题 |\n| --- | --- |\n| 内容 | 内容 |\n',code:'\n~~~python\n'+t+'\n~~~\n'}
    body.setRangeText(block[key],body.selectionStart,body.selectionEnd,'end')
    body.dispatchEvent(new Event('input',{bubbles:true}))
    body.focus()
  })
  document.querySelectorAll('[data-discard]').forEach(btn=>btn.onclick=e=>{
    if(!confirm('删除这份自动草稿？'))e.preventDefault()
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
    const issue=document.querySelector('#save-issue')
    const data=new FormData(writer)
    data.set('action',e.submitter?.value || 'draft')
    const buttons=writer.querySelectorAll('button[type=submit],button[name=action]')
    buttons.forEach(b=>b.disabled=true)
    const checkpoint=generation
    try {
      const response=await fetch(location.pathname,{method:'POST',body:data,headers:{Accept:'application/json'}})
      if (!response.ok || !response.redirected) {
        if (response.status===409) throw Error('文章已在其他窗口更新。请先复制正文，再与最新版比较。')
        if (response.status===403) throw Error('登录已过期，请在新窗口重新登录。')
        const message=response.headers.get('Content-Type')?.includes('json') ? (await response.json()).error : ''
        throw Error(message || '保存失败，请检查标题、标签、时间和正文。')
      }
      if (generation!==checkpoint) throw Error('上一版已保存，提交期间有新修改，请复制后核对。')
      dirty=false
      try { sessionStorage.removeItem(cacheKey) } catch {}
      location.assign(response.url+(data.get('action')==='schedule'?'#articles':''))
    } catch (error) {
      dirty=true
      issue.hidden=false
      issue.querySelector('p').textContent=error instanceof TypeError ? '未能确认保存结果。请检查网络并核对最新版。' : error.message
      issue.scrollIntoView({block:'center'})
      buttons.forEach(b=>b.disabled=false)
    }
  })
  document.querySelector('#copy-draft').onclick=async()=>{
    try { await navigator.clipboard.writeText(body.value); notifyUser('正文已复制') }
    catch { body.focus(); body.select(); notifyUser('请手动复制选中的内容') }
  }
}
