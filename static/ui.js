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
