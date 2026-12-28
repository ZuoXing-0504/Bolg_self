let feedbackTimer
function notifyUser(message, sticky=false) {
  const status=document.querySelector('#feedback')
  clearTimeout(feedbackTimer)
  status.textContent=message
  status.hidden=false
  if (!sticky) feedbackTimer=setTimeout(()=>status.hidden=true,4200)
}
window.addEventListener('offline',()=>notifyUser('网络已断开，恢复后再提交。',true))
window.addEventListener('online',()=>notifyUser('网络已恢复'))
if (!navigator.onLine) notifyUser('网络已断开，恢复后再提交。',true)
for (const img of document.querySelectorAll('.card img')) {
  function done() {
    img.classList.remove('awaiting')
    if (!img.naturalWidth && !img.src.endsWith('/static/forest.webp')) img.src='/static/forest.webp'
  }
  img.addEventListener('error', done)
  img.addEventListener('load', done)
  if (img.complete) done()
  else img.classList.add('awaiting')
}
document.querySelectorAll('.notice[role=status]').forEach(p=>notifyUser(p.textContent.trim()))

const rssBox=document.querySelector('#rss-box')
document.querySelector('#subscribe')?.addEventListener('click',e=>{
  if (rssBox.showModal) {e.preventDefault();rssBox.showModal()}
})
document.querySelectorAll('[data-copy-link]').forEach(button=>{
  button.onclick=async()=>{
    const field=button.closest('dialog').querySelector('input')
    field.select()
    try {await navigator.clipboard.writeText(field.value);button.textContent='已复制'}
    catch {button.textContent='请手动复制已选地址'}
  }
})
const searchTerm=document.querySelector('[data-query]')?.dataset.query
if (searchTerm) {
  for (const target of document.querySelectorAll('.excerpt h2,.excerpt p')){
    const source=target.textContent
    let cursor=0
    const fragment=document.createDocumentFragment()
    while (cursor<source.length){
      const index=source.toLowerCase().indexOf(searchTerm.toLowerCase(),cursor)
      if (index<0) break
      fragment.append(source.slice(cursor,index))
      const mark=document.createElement('mark')
      mark.textContent=source.slice(index,index+searchTerm.length)
      fragment.append(mark)
      cursor=index+searchTerm.length
    }
    fragment.append(source.slice(cursor))
    target.replaceChildren(fragment)
  }
}


document.querySelector('#share-note')?.addEventListener('click',()=>{
  document.querySelector('#note-sheet').showModal()
})
for (const form of document.querySelectorAll('form')) {
  const fields=form.querySelectorAll('input[type=password]')
  if (!fields.length || !form.elements.password) continue
  const toggle=document.createElement('input')
  toggle.type='checkbox'
  toggle.autocomplete='off'
  const row=document.createElement('label')
  row.className='check-line'
  row.append(toggle,'显示密码')
  fields[fields.length-1].closest('label').after(row)
  toggle.onchange=()=>fields.forEach(el=>el.type=toggle.checked?'text':'password')
  const {password,repeat}=form.elements
  if (!password || !repeat) continue
  const hint=document.createElement('small')
  hint.setAttribute('role','status')
  row.before(hint)
  function validatePasswords(){
    const value=password.value
    const mismatch=repeat.value && repeat.value!==value
    repeat.setCustomValidity(mismatch?'两次输入的密码不一致':'')
    const mixed=[/[a-z]/,/[A-Z]/,/[0-9]/,/[^a-zA-Z0-9]/].filter(r=>r.test(value)).length
    const strength=value.length>=16 && new Set(value).size>=8 && mixed>=2?'较强':
      value.length>=12 && new Set(value).size>=6?'一般':'偏弱，建议使用更长的独特密码'
    hint.textContent=(value.length<password.minLength?'至少 '+password.minLength+' 位':'密码强度 '+strength)
      +(mismatch?' · 两次输入不一致':repeat.value?' · 两次输入一致':'')
    hint.classList.toggle('error',!!mismatch)
  }
  form.addEventListener('input',validatePasswords)
}
for (const form of document.querySelectorAll('form.note-box, form[action="/me/profile"]')){
  form.addEventListener('change',()=>{
    const fields=[...form.querySelectorAll('input[type=file]')]
    const sizes=fields.map(f=>f.files[0]?.size || 0)
    const total=sizes.reduce((a,b)=>a+b,0)
    fields.forEach((f,i)=>f.setCustomValidity(sizes[i]>4194304?'单张图片最多 4 MiB':
      total>5*1024*1024-8192?'图片合计过大，请分开上传':''))
    fields.find(f=>!f.validity.valid)?.reportValidity()
  })
}
