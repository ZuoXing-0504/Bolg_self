(() => {
  const file = document.getElementById('asset-file')
  if (!file) return
  const writer = document.getElementById('writer')
  const upload = document.getElementById('choose-file')
  const status = document.getElementById('asset-status')
  const preview = document.getElementById('cover-preview')
  const selected = writer?.elements.cover
  const dialog = document.getElementById('cover-library')
  const results = document.getElementById('library-results')
  const search = document.getElementById('filter-assets')
  const more = document.getElementById('more-assets')
  const feedback = document.getElementById('library-status')
  let loading = false
  function updateCover(value) {
    selected.value = value
    preview.src = value.startsWith('/media/') ? value : '/static/' + value + '.webp'
    selected.dispatchEvent(new Event('input', {bubbles:true}))
  }
  upload.onclick = () => file.click()
  file.onchange = async () => {
    const files = Array.from(file.files)
    file.value = ''
    for (const image of files) if (!await uploadOne(image)) return
    if (!writer && files.length) location.assign('/studio/files')
  }
  async function uploadOne(image) {
    if (image.size >= 5 * 1024 * 1024) {
      status.textContent = '请选择小于 5 MB 的图片。'
      return
    }
    const data = new FormData()
    data.append('image',image)
    data.append('csrf',file.dataset.csrf)
    data.append('purpose','cover')
    status.textContent = '正在上传并处理图片…'
    loading = upload.disabled = true
    try {
      const response = await fetch('/upload',{method:'POST',body:data})
      if (response.status === 413) throw Error('文件过大，请压缩到 5 MB 以内。')
      const result = await response.json().catch(() => ({}))
      if (!response.ok || !result.url) throw Error(result.error || '上传失败，请刷新后重试。')
      if (!writer) return true
      updateCover(result.url)
      status.textContent = '已上传至素材库并选为封面。'
    } catch (error) {
      status.textContent = error.message
    } finally {
      loading = upload.disabled = false
    }
  }
  if (!writer) {
    document.querySelector('#batch')?.addEventListener('submit',e=>{
      if(!document.querySelector('.pick-file input:checked')){
        notifyUser('请先选择素材')
        e.preventDefault()
      } else if(e.submitter.value==='remove'&&!confirm('永久删除选中的未引用图片？'))e.preventDefault()
    })
    return
  }
  const crop=document.querySelector('#crop-sheet')
  const canvas=crop.querySelector('canvas')
  function draw(){
    const w=preview.naturalWidth,h=preview.naturalHeight
    const k=Math.max(canvas.width/w,canvas.height/h)*document.querySelector('#scale').value/100
    const x=(canvas.width-w*k)*document.querySelector('#pan-x').value/100
    const y=(canvas.height-h*k)*document.querySelector('#pan-y').value/100
    const ctx=canvas.getContext('2d')
    ctx.clearRect(0,0,canvas.width,canvas.height)
    ctx.drawImage(preview,x,y,w*k,h*k)
  }
  document.querySelector('#crop-cover').onclick=async()=>{
    try {await preview.decode();draw();crop.showModal()} catch {notifyUser('封面暂不可用')}
  }
  crop.oninput=draw
  document.querySelector('#cancel-crop').onclick=()=>crop.close()
  document.querySelector('#apply-crop').onclick=()=>{
    crop.close()
    canvas.toBlob(blob=>uploadOne(new File([blob],'裁切封面.webp',{type:'image/webp'})),'image/webp',.94)
  }
  writer.addEventListener('submit', event => {
    if (loading) {
      event.preventDefault()
      event.stopImmediatePropagation()
      status.textContent = '封面上传中，请稍后保存。'
    }
  },true)
  let sequence = 0, page = 0, query = ''
  async function load(next) {
    const ticket = ++sequence
    more.hidden = true
    if (next === 1) {
      results.replaceChildren()
      query = search.elements.q.value
    }
    feedback.textContent = '正在读取素材…'
    try {
      const params = new URLSearchParams({pick:'1',q:query,page:next})
      const response = await fetch('/studio/files?' + params)
      if (!response.ok) throw Error()
      const data = await response.json()
      if (sequence !== ticket) return
      page = next
      more.hidden = !data.more
      feedback.textContent = data.items.length ? '' : '没有匹配的图片，可返回编辑器上传。'
      for (const item of data.items) {
        const button = document.createElement('button')
        button.className = 'tile'
        button.dataset.cover = item.url
        button.title = item.name
        const img = new Image()
        img.loading = 'lazy'
        img.alt = ''
        img.src = item.url
        button.append(img,item.name)
        results.append(button)
      }
    } catch {
      if (sequence === ticket) feedback.textContent = '读取失败，请重新打开素材库。'
    }
  }
  document.getElementById('choose-cover').onclick = () => {
    if (loading) return
    search.reset()
    dialog.showModal()
    dialog.scrollTop = 0
    load(1)
  }
  dialog.addEventListener('click', event => {
    const tile = event.target.closest('[data-cover]')
    if (tile) {
      updateCover(tile.dataset.cover)
      status.textContent = '已选择封面。'
      dialog.close()
    }
  })
  search.onsubmit = event => { event.preventDefault(); load(1) }
  more.onclick = () => load(page + 1)
  document.getElementById('close-library').onclick = () => dialog.close()
})()
