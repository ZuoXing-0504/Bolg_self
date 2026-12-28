const area = document.querySelector('#comments')
const composer = document.querySelector('#composer')
const target = document.querySelector('#reply-target')
const slot = document.querySelector('#composer-slot')
const sendCode = document.querySelector('#send-code')
sendCode?.addEventListener('click', async () => {
  const {email, csrf, code} = sendCode.form.elements
  if (!email.reportValidity()) return
  const status = document.querySelector('#mail-status')
  const body = new FormData()
  body.append('email', email.value)
  body.append('purpose', sendCode.form.dataset.purpose)
  body.append('csrf', csrf.value)
  sendCode.disabled = true
  status.textContent = '正在发送…'
  try {
    const r = await fetch('/register/code', {method:'POST', body})
    const result = r.headers.get('Content-Type')?.includes('application/json') ? await r.json() : {}
    if (!r.ok) throw Error(result.error || (r.status === 429 ? '发送太频繁，请稍后重试。' : '请刷新页面重试。'))
    status.textContent = '符合条件的邮箱将收到验证码，10 分钟内有效。请检查垃圾邮件。'
    code.focus()
    let left = 60
    sendCode.textContent = '60 秒'
    const timer = setInterval(() => {
      left--
      sendCode.textContent = left ? left + ' 秒' : '重新发送'
      if (!left) {
        clearInterval(timer)
        sendCode.disabled = false
      }
    }, 1000)
  } catch (err) {
    status.textContent = err.message
    sendCode.disabled = false
  }
})

function startReply(link) {
  target.hidden = !link
  composer.elements.reply.value = link?.dataset.id || '0'
  if (link) {
    target.querySelector('span').textContent = '回复 @' + link.dataset.name
    link.closest('.message').append(composer)
  } else {
    slot.append(composer)
  }
  composer.elements.content.focus()
}

async function submitData(path, form) {
  const r = await fetch(path, {method: 'POST', body: form, headers: {Accept: 'application/json'}})
  if (r.status === 429) throw Error('操作太快，请稍后重试。')
  if (r.status === 403) throw Error('页面已过期，请复制内容后刷新。')
  if (!r.headers.get('Content-Type')?.includes('application/json')) throw Error('操作失败，请稍后重试。')
  const data = await r.json()
  if (!r.ok) throw Error(data.error)
  return data
}

area?.addEventListener('click', async e => {
  const btn = e.target.closest('button')
  if (!btn) return
  if (btn.classList.contains('reply')) startReply(btn)
  if (btn.id === 'cancel-reply') startReply(null)
  if (btn.classList.contains('like')) {
    btn.disabled = true
    try {
      const data = new FormData()
      data.append('csrf', area.dataset.token)
      const result = await submitData('/comments/' + btn.dataset.id + '/like',data)
      btn.setAttribute('aria-pressed', String(result.liked))
      btn.querySelector('span').textContent = result.count
    } catch (err) { notifyUser(err.message) }
    finally { btn.disabled = false }
  }
})

composer?.addEventListener('submit', async e => {
  e.preventDefault()
  const submit = composer.querySelector('.submit')
  submit.disabled = true
  try {
    const result = await submitData(composer.action, new FormData(composer))
    composer.elements.content.value = ''
    const dest = new URL(result.location, location.origin)
    if (dest.pathname === location.pathname && dest.search === location.search) {
      location.hash = dest.hash
      location.reload()
    } else location.assign(dest.href)
  } catch (err) {
    composer.querySelector('.form-error').textContent = err.message
    submit.disabled = false
  }
})

area?.addEventListener('click', async event => {
  const btn = event.target.closest('.more-replies')
  if (!btn) return
  btn.disabled = true
  const {root, start} = btn.dataset
  try {
    const response = await fetch('/comments/' + root + '/replies?start=' + start)
    if (!response.ok) throw Error()
    const batch = document.createElement('template')
    batch.innerHTML = await response.text()
    const earlier = btn === btn.parentElement.firstElementChild
    for (const el of batch.content.querySelectorAll('button.more-replies')) {
      if ((Number(el.dataset.start) < Number(start)) !== earlier) el.remove()
    }
    btn.replaceWith(batch.content)
  } catch {
    btn.disabled = false
    btn.textContent = '加载失败，点击重试'
  }
})

document.addEventListener('click', event => {
  if (event.target.closest('[data-remove]') && !confirm('确定移除这条内容？删除动态也会删除其下的评论。')) event.preventDefault()
})
