// SPDX-License-Identifier: GPL-3.0-only
import { logout } from './listen-api.js?v=042a'

if (window.parent !== window) {
  for (const link of document.querySelectorAll('a[href="./listen.html"]')) {
    link.addEventListener('click', (event) => {
      event.preventDefault()
      window.parent.postMessage({ type: 'sunrain:close-admin' }, location.origin)
    })
  }
}

const $ = (selector) => document.querySelector(selector)
const labels = {
  brand: '曦宝music|Xibao Music',
  title: '账号审核|Account requests',
  listen: '播放器|Player',
  language: 'English|简体中文',
  manage: '管理用户|Manage users',
  create: '新建用户|Create user',
  pending: '待审核|Pending',
  refresh: '刷新列表|Refresh',
  empty: '暂无待审核的账号申请。|No pending requests.',
  loading: '正在加载申请…|Loading requests…',
  retry: '重试|Retry',
  signIn: '前往登录|Sign in',
  switchUser: '退出并切换账号|Sign out and switch accounts',
  invalidPassword:
    '无法使用此初始密码，请按上面的规则换一个。|Choose a different initial password that meets the requirements above.',
  expired: '请先使用管理员账号登录。|Sign in as an administrator to continue.',
  forbidden:
    '只有管理员可以审核账号申请。|Only administrators can review account requests.',
  changed: '登录账号已变更，请重新加载。|Your session changed. Please reload.',
  failure:
    '无法加载申请，请稍后重试。|Could not load requests. Please try again later.',
  approve: '通过|Approve',
  reject: '拒绝|Reject',
  approveTitle: '通过账号申请|Approve request',
  rejectTitle: '拒绝账号申请|Reject request',
  approval:
    '将创建普通用户。请先确认申请人身份，再私下告知初始密码。|This creates a regular user. Verify the applicant’s identity and share the initial password privately.',
  rejection:
    '确认拒绝该申请？这将从列表中移除申请，不会创建账号。|Reject this request? It will be removed without creating an account.',
  password: '初始密码|Initial password',
  confirm: '确认初始密码|Confirm initial password',
  rules:
    '请输入 12–128 个字符，首尾不能有空白字符。|Use 12–128 characters with no leading or trailing whitespace.',
  mismatch: '两次输入的密码不一致。|Passwords do not match.',
  cancel: '取消|Cancel',
  accept: '通过并创建|Approve and create',
  decline: '确认拒绝|Reject request',
  saving: '处理中…|Saving…',
  approved:
    '已创建普通用户。请私下将初始密码告知申请人。|Account created. Share the initial password privately.',
  rejected: '已拒绝申请。|Request rejected.',
  missing: '未找到这条申请，请刷新列表。|Request not found. Refresh the list.',
  conflict:
    '该账号可能已存在或申请已处理，请核对用户和申请列表。|The user may already exist or the request may have been processed. Check users and pending requests.',
  uncertain:
    '无法确认处理结果，请核对用户和申请列表后再试。|Could not confirm the result. Check users and pending requests before retrying.',
}
let english = (localStorage.getItem('locale') || '').startsWith('en')
const t = (key) => labels[key].split('|')[english ? 1 : 0]
const dialog = $('dialog')
const form = $('#review')
const userId = localStorage.getItem('userId')
let pending = []
let selected
let notice
let saving = false

function render() {
  document.documentElement.lang = english ? 'en' : 'zh-Hans'
  document.title = t('brand') + ' · ' + t('title')
  document.querySelectorAll('[data-t]').forEach((el) => {
    el.textContent = t(el.dataset.t)
  })
  $('#notice').textContent = notice ? t(notice) : ''
  $('#count').textContent = pending.length
  $('.empty').hidden = pending.length !== 0
  const dates = new Intl.DateTimeFormat(english ? 'en' : 'zh-CN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
  $('#requests').replaceChildren(
    ...pending.map((row) => {
      const li = $('#request').content.firstElementChild.cloneNode(true)
      li.querySelector('bdi').textContent = row.username
      const time = li.querySelector('time')
      time.dateTime = row.createdAt
      time.textContent = dates.format(new Date(row.createdAt))
      for (const action of ['approve', 'reject']) {
        const button = li.querySelector('.' + action)
        button.textContent = t(action)
        button.setAttribute('aria-label', t(action) + ' ' + row.username)
        button.onclick = () => review(row, action)
      }
      return li
    }),
  )
}

function sessionIssue() {
  if (
    localStorage.getItem('is-authenticated') !== 'true' ||
    !localStorage.getItem('token')
  )
    return 'expired'
  if (localStorage.getItem('role') !== 'admin') return 'forbidden'
  if (localStorage.getItem('userId') !== userId) return 'changed'
}

function hideRequests(message) {
  form.reset()
  dialog.close()
  $('#who').textContent = ''
  selected = undefined
  pending = []
  notice = message
  $('#users').hidden = $('#pending').hidden = true
  $('#signIn').hidden = !['expired', 'forbidden'].includes(message)
  $('#signIn').dataset.t = message === 'forbidden' ? 'switchUser' : 'signIn'
  $('#retry').hidden = !['failure', 'changed'].includes(message)
  $('#notice').classList.toggle('error', message !== 'loading')
  render()
}

async function call(path, payload) {
  const issue = sessionIssue()
  if (issue) throw new Error(issue)
  const token = localStorage.getItem('token')
  const response = await fetch('/studio/api/registrations' + path, {
    method: payload ? 'POST' : 'GET',
    mode: 'same-origin',
    redirect: 'error',
    cache: 'no-store',
    headers: {
      'X-ND-Authorization': 'Bearer ' + token,
      Accept: 'application/json',
      ...(payload && { 'Content-Type': 'application/json' }),
    },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(25000),
  })
  if (sessionIssue()) throw new Error('changed')
  if (response.status !== 200)
    throw Object.assign(new Error(), { status: response.status })
  const data = await response.json()
  if (sessionIssue()) throw new Error('changed')
  const refreshed = response.headers.get('X-ND-Authorization')
  if (refreshed && token === localStorage.getItem('token'))
    localStorage.setItem('token', refreshed.replace(/^Bearer /i, ''))
  return data
}

function accessError(error) {
  return sessionIssue() || { 401: 'expired', 403: 'forbidden' }[error.status]
}

async function load() {
  hideRequests('loading')
  try {
    const { requests } = await call('')
    if (!Array.isArray(requests)) throw new Error()
    pending = requests
    notice = null
    $('#users').hidden = $('#pending').hidden = false
    render()
  } catch (error) {
    hideRequests(accessError(error) || 'failure')
  }
}

function review(row, action) {
  const issue = sessionIssue()
  if (issue) return hideRequests(issue)
  selected = { id: row.id, action }
  const approve = action === 'approve'
  form.reset()
  $('#who').textContent = row.username
  $('#action').textContent = t(approve ? 'approveTitle' : 'rejectTitle')
  $('#details').textContent = t(approve ? 'approval' : 'rejection')
  $('fieldset').hidden = $('fieldset').disabled = !approve
  $('#submit').textContent = t(approve ? 'accept' : 'decline')
  $('#error').textContent = ''
  dialog.showModal()
  $(approve ? '#password' : '#cancel').focus()
}

form.onsubmit = async (event) => {
  event.preventDefault()
  if (saving || !selected) return
  const { id, action } = selected
  const approve = action === 'approve'
  const password = $('#password').value
  const error = $('#error')
  if (approve) {
    const length = Array.from(password).length
    if (length < 12 || length > 128 || password.trim() !== password) {
      error.textContent = t('rules')
      return $('#password').focus()
    }
    if (password !== $('#confirm').value) {
      error.textContent = t('mismatch')
      return $('#confirm').focus()
    }
  }
  error.textContent = ''
  saving =
    $('#cancel').disabled =
    $('#submit').disabled =
    $('fieldset').disabled =
      true
  $('#submit').textContent = t('saving')
  try {
    const result = await call(
      '/' + encodeURIComponent(id) + '/' + action,
      approve ? { password } : {},
    )
    if (!result?.message) throw new Error()
    dialog.close()
    pending = pending.filter((row) => row.id !== id)
    notice = approve ? 'approved' : 'rejected'
    render()
    $('#refresh').focus()
  } catch (err) {
    const issue = accessError(err)
    if (issue) return hideRequests(issue)
    error.textContent = t(
      { 400: 'invalidPassword', 404: 'missing', 409: 'conflict' }[err.status] ||
        'uncertain',
    )
  } finally {
    form.reset()
    saving = $('#cancel').disabled = $('#submit').disabled = false
    $('fieldset').disabled = !approve
    $('#submit').textContent = t(approve ? 'accept' : 'decline')
  }
}

dialog.oncancel = (event) => {
  if (saving) event.preventDefault()
}
dialog.onclose = () => {
  form.reset()
  selected = undefined
}
$('#cancel').onclick = () => dialog.close()
$('#language').onclick = () => {
  english = !english
  localStorage.setItem('locale', english ? 'en' : 'zh-Hans')
  render()
}
$('#refresh').onclick = load
$('#retry').onclick = () => location.reload()
$('#signIn').onclick = () => {
  if (userId === localStorage.getItem('userId')) logout()
}
window.addEventListener('storage', () => {
  const issue = sessionIssue()
  if (issue) hideRequests(issue)
})
window.addEventListener('pagehide', () => hideRequests('loading'))
window.addEventListener('pageshow', (event) => {
  if (event.persisted) load()
})
load()
