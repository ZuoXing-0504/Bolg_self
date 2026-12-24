const file = document.querySelector('#file')
const body = document.querySelector('textarea[name=body]')
document.querySelector('.danger')?.addEventListener('click', e => {
  if (!confirm('确定永久删除这篇文章吗？')) e.preventDefault()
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
    body.focus()
  } catch {
    alert('上传失败，请检查文件类型、大小及连接。')
  } finally {
    file.value = ''
    buttons.forEach(b => b.disabled = false)
  }
})
