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
