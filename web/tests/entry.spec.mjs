import { test, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const site = 'http://127.0.0.1:18766'
const button = (page, name) => page.getByRole('button', { name, exact: true })
const shot = async (page, name) => {
  if (process.env.BP_SHOTS)
    await page.screenshot({ path: resolve(process.env.BP_SHOTS, name + '.png'), fullPage: true })
}
async function login(page, email) {
  await page.getByLabel('邮箱地址').fill(email)
  await button(page, '发送验证码').click()
  await expect(page.getByLabel('验证码')).toBeVisible()
  const code = readFileSync(resolve('..', process.env.BP_TEST_DB, 'local', 'test-mail'), 'utf8')
  await page.getByLabel('验证码').fill(code)
  await button(page, '登录并继续').click()
  await expect(button(page, '我的账户')).toBeVisible()
}
async function choose(page, number = '306') {
  await page.getByLabel('公寓', { exact: true }).selectOption('学五楼')
  await page.getByLabel('宿舍号').fill(number)
  await expect(page.getByLabel('楼层')).toHaveValue('3')
}
test('landing on different screens and campus change clears incompatible selections', async ({ page }) => {
  await page.goto(site)
  await expect(page.getByRole('heading', { name: '宿舍电量查询' })).toBeVisible()
  for (const width of [1280, 820, 720, 390, 320]) {
    await page.setViewportSize({ width, height: 850 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const fields = await page
      .locator('select')
      .evaluateAll((items) => items.map((el) => el.getBoundingClientRect().height))
    expect(fields).toHaveLength(3)
    expect(Math.max(...fields)).toBeLessThanOrEqual(50)
    await expect(button(page, '查询电量')).toBeInViewport()
    await shot(page, 'lookup-' + width)
  }
  await choose(page)
  await page.getByLabel('校区', { exact: true }).selectOption('沙河')
  await expect(page.getByLabel('宿舍号')).toHaveValue('')
  await page.getByLabel('公寓', { exact: true }).selectOption('S2')
  await page.getByLabel('楼层').selectOption('3')
  await page.getByLabel('宿舍号').fill('311')
  await button(page, '查询电量').click()
  await expect(page.getByText(/暂未接入可用的查电服务/)).toBeVisible()
  await expect(page.getByText('未扣除访客次数。')).toBeVisible()
  await expect(page.locator('a[href*="bupt.edu.cn"]')).toHaveCount(0)
})
test('guest success once, same room after email login, repeated query and two independent subscriptions', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 845 })
  await page.goto(site)
  await choose(page, '307')
  await button(page, '查询电量').click()
  await expect(page.getByText(/只有过期读数/)).toBeVisible()
  await page.getByLabel('宿舍号').fill('5-306')
  const request = page.waitForRequest((r) => r.url().endsWith('/api/query'))
  await button(page, '查询电量').click()
  expect((await request).postDataJSON()).toEqual({
    campus: '西土城',
    building: '学五楼',
    floor: 3,
    number: '306',
  })
  await expect(page.locator('.watts')).toContainText('7.16')
  await expect(button(page, '登录后继续查询')).toBeVisible()
  await shot(page, 'guest-result')
  await button(page, '登录后继续查询').click()
  await shot(page, 'login')
  await login(page, 'a@bupt.edu.cn')
  await expect(page.getByLabel('宿舍号')).toHaveValue('5-306')
  await button(page, '再次查询').click()
  await expect(page.locator('.watts')).toContainText('7.16')
  await button(page, '提醒设置').click()
  await page.getByLabel('推送时间（北京时间）').fill('21:45')
  await expect(page.getByRole('switch', { name: '邮件推送' })).toHaveAttribute('aria-checked', 'true')
  await shot(page, 'plan')
  await button(page, '保存提醒计划').click()
  await expect(page.getByText(/每天 21:45/)).toBeVisible()
  await button(page, '站内消息').click()
  await expect(page.getByText('宿舍电量偏低', { exact: true })).toBeVisible()
  await button(page, '关闭').click()
  await page.reload()
  await expect(page.getByLabel('宿舍号')).toHaveValue('306')
  await expect(page.getByText(/每天 21:45/)).toBeVisible()
  await button(page, '查询电量').click()
  await expect(page.locator('.watts')).toContainText('7.16')
  await shot(page, 'member-result')
  await expect(page.locator('.home-value')).toHaveText('7.16')
  await button(page, '暂停提醒').click()
  await expect(button(page, '恢复提醒')).toBeVisible()
  await expect(page.getByText('已暂停', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByText(/每天 21:45/)).toBeVisible()
  await expect(page.locator('.home-value')).toHaveText('7.16')
  await button(page, '恢复提醒').click()
  await expect(button(page, '暂停提醒')).toBeVisible()
  await expect(page.getByText(/每天 21:45/)).toBeVisible()
  await button(page, '我的账户').click()
  await button(page, '退出登录').click()
  await expect(page.getByText('访客次数已用完')).toBeVisible()
  await expect(page.locator('.watts')).toHaveCount(0)
  await expect(page.getByLabel('宿舍号')).toHaveValue('')
  await button(page, '邮箱登录').click()
  await login(page, 'b@bupt.edu.cn')
  await choose(page)
  await button(page, '查询电量').click()
  await expect(page.locator('.watts')).toContainText('7.16')
  await button(page, '提醒设置').click()
  await page.getByRole('switch', { name: '低电量提醒' }).click()
  await button(page, '保存提醒计划').click()
  await expect(page.getByText(/2 人订阅/)).toBeVisible()
  await button(page, '查看全部').click()
  await expect(page.locator('table')).toContainText('7.16')
  await expect(page.locator('body')).not.toContainText('粘贴')
})
test('a pending plan never unlocks a reading, zero is a successful query', async ({ page }) => {
  await page.goto(site)
  await page.getByLabel('校区', { exact: true }).selectOption('沙河')
  await page.getByLabel('公寓', { exact: true }).selectOption('A')
  await page.getByLabel('宿舍号').fill('301')
  await button(page, '登录并设置提醒').click()
  await login(page, 'new@bupt.edu.cn')
  await button(page, '保存提醒计划').click()
  await expect(page.getByText('等待接入', { exact: true })).toBeVisible()
  await button(page, '查询电量').click()
  await expect(page.getByText(/暂未接入可用的查电服务/)).toBeVisible()
  await expect(page.locator('.watts')).toHaveCount(0)
  await page.getByLabel('校区').selectOption('西土城')
  await choose(page, '308')
  await button(page, '查询电量').click()
  await expect(page.locator('.watts')).toContainText('0.00')
  await expect(page.getByText('沙河 · A · 301')).toBeVisible()
})
test('no account and no data service: clear status, no fabricated reading or unrelated navigation', async ({
  page,
}) => {
  await page.goto('http://127.0.0.1:18767')
  await choose(page)
  await button(page, '查询电量').click()
  await expect(page.getByText(/暂时没有可用的电量数据源/)).toBeVisible()
  await expect(page.getByText('未扣除访客次数。')).toBeVisible()
  await expect(page.locator('.watts')).toHaveCount(0)
  await expect(page.getByText('北邮统一认证', { exact: true })).toHaveCount(0)
  await expect(page.locator('input[type=password]')).toHaveCount(0)
})

test('guest is prompted only when the source asks, then sees the result without logging into the site', async ({
  page,
}) => {
  const room = { campus: '西土城', building: '学五楼', floor: 3, number: '306' }
  let authorization,
    redeems = 0
  await page.route('**/api/query', (r) => r.fulfill({ json: { state: 'authorization_required' } }))
  await page.route('**/api/query/authorize', (r) => {
    authorization = r.request().postDataJSON()
    return r.fulfill({ json: { url: site + '/?lookup=ready' } })
  })
  await page.route('**/api/query/result', (r) => {
    redeems++
    return r.fulfill({
      json: {
        state: 'ok',
        room,
        remaining: 20.01,
        source: 'authorized',
        observed: Math.floor(Date.now() / 1000),
      },
    })
  })
  await page.goto(site)
  await expect(button(page, '北邮统一认证')).toHaveCount(0)
  await choose(page)
  await button(page, '查询电量').click()
  await expect(button(page, '北邮统一认证')).toBeVisible()
  await expect(page.locator('input[type=checkbox]')).toHaveCount(0)
  await shot(page, 'authorization-choice')
  await button(page, '北邮统一认证').click()
  await expect(page.locator('.watts')).toContainText('20.01')
  expect(authorization).toEqual({ room, monitor: false })
  expect(redeems).toBe(1)
  await expect(page).toHaveURL(site + '/')
  await expect(button(page, '登录后继续查询')).toBeVisible()
  await expect(page.getByLabel('宿舍号')).toHaveValue('306')
})

test('email suffix selection, per-address cooldown, refresh and account details', async ({ page }) => {
  let sends = 0
  page.on('request', (r) => {
    if (r.url().endsWith('/api/auth/email/send')) sends++
  })
  await page.setViewportSize({ width: 390, height: 820 })
  await page.goto(site)
  await button(page, '邮箱登录').click()
  const input = page.getByLabel('邮箱地址')
  await input.fill('Sample@unsupported.invalid')
  await button(page, '发送验证码').click()
  await expect(page.getByRole('alert')).toContainText('暂不支持')
  expect(sends).toBe(0)
  await input.fill('Sample')
  for (const domain of ['qq.com', '163.com', 'bupt.edu.cn', 'bupt.cn', 'gmail.com']) {
    await button(page, '@' + domain).click()
    await expect(input).toHaveValue('sample@' + domain)
  }
  await button(page, '发送验证码').click()
  await expect(page.getByText('sample@gmail.com', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: /秒后重发/ })).toBeDisabled()
  await shot(page, 'code-390')
  await button(page, '换个邮箱').click()
  await expect(page.getByRole('button', { name: /秒后可发送/ })).toBeDisabled()
  await button(page, '返回填写已收到的验证码').click()
  await expect(page.getByLabel('验证码')).toBeVisible()
  await button(page, '换个邮箱').click()
  await button(page, '@163.com').click()
  await expect(button(page, '发送验证码')).toBeEnabled()
  await button(page, '发送验证码').click()
  const codeInput = page.getByLabel('验证码')
  await expect(codeInput).toBeVisible()
  await page.setViewportSize({ width: 320, height: 650 })
  const dialog = page.getByRole('dialog')
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
  await codeInput.fill('01a 2-3')
  await expect(codeInput).toHaveValue('0123')
  await expect(button(page, '登录并继续')).toBeDisabled()
  await page.reload()
  await button(page, '邮箱登录').click()
  await expect(codeInput).toHaveValue('')
  await expect(page.getByText('sample@163.com', { exact: true })).toBeVisible()
  const pending = await page.evaluate(() => JSON.parse(sessionStorage.getItem('bp-pending-email')))
  expect(Object.keys(pending).sort()).toEqual(['email', 'expires', 'retry'])
  const code = readFileSync(resolve('..', process.env.BP_TEST_DB, 'local', 'test-mail'), 'utf8')
  await codeInput.fill(code)
  const verify = page.waitForResponse((r) => r.url().endsWith('/api/auth/email/verify'), { timeout: 5000 })
  await codeInput.press('Enter')
  expect((await verify).status()).toBe(200)
  await button(page, '我的账户').click()
  await expect(page.getByText('sample@163.com', { exact: true })).toBeVisible()
  await expect(page.getByText(/本次登录有效至/)).toBeVisible()
  expect(await page.evaluate(() => sessionStorage.getItem('bp-pending-email'))).toBeNull()
  expect(sends).toBe(2)
  await page.setViewportSize({ width: 390, height: 820 })
  await shot(page, 'account-390')
  await button(page, '退出登录').click()
  await expect(button(page, '邮箱登录')).toBeVisible()
})

test('honor server retry time, keep email selection editable, and withdraw expired code', async ({
  page,
}) => {
  await page.route('**/api/auth/email/send', (route) => {
    if (route.request().postDataJSON().email.endsWith('@qq.com'))
      return route.fulfill({
        status: 429,
        headers: { 'Retry-After': '30' },
        json: { detail: '请稍后重试。' },
      })
    return route.fulfill({ json: { ok: true, expires_in: 1, resend_in: 0 } })
  })
  await page.goto(site)
  await button(page, '邮箱登录').click()
  await page.getByLabel('邮箱地址').fill('sample@qq.com')
  await button(page, '发送验证码').click()
  await expect(page.getByRole('alert')).toHaveText('请稍后重试。')
  await expect(page.getByRole('button', { name: /秒后可发送/ })).toBeDisabled()
  await button(page, '@bupt.cn').click()
  await button(page, '发送验证码').click()
  await expect(page.getByText('验证码已过期')).toBeVisible()
  await expect(button(page, '登录并继续')).toBeDisabled()
  await expect(button(page, '重新发送')).toBeEnabled()
  expect(await page.evaluate(() => sessionStorage.getItem('bp-pending-email'))).toBeNull()
})

test('campus coverage reflects configuration without sending a query', async ({ page }) => {
  let lookedUp = false
  page.on('request', (r) => {
    if (r.url().endsWith('/api/query')) lookedUp = true
  })
  await page.goto(site)
  await expect(button(page, '查看接入情况')).toContainText('可直接查询')
  await page.getByLabel('校区', { exact: true }).selectOption('沙河')
  await expect(button(page, '查看接入情况')).toContainText('暂未接入')
  await button(page, '查看接入情况').click()
  const modal = page.getByRole('dialog')
  await expect(modal).toContainText('西土城')
  await expect(modal).toContainText('沙河')
  await expect(modal).toContainText('等待接入')
  await button(page, '关闭').click()
  expect(lookedUp).toBe(false)
})
test('approved browser waits for a private reading without auto-spending a lookup or sending it to the school', async ({
  page,
}) => {
  const room = { campus: '西土城', building: '学五楼', floor: 3, number: '306' }
  let state = 'guest',
    lookups = 0,
    deviceReads = 0
  await page.route('**/api/query', (route) => {
    lookups++
    return route.abort()
  })
  await page.route('**/api/display/request', (route) => {
    state = 'pending'
    return route.fulfill({
      json: { state, ref: 'BTESTOFFLINE', expires: Math.floor(Date.now() / 1000) + 1200 },
    })
  })
  await page.route('**/api/display', (route) =>
    route.fulfill({ json: { state, ready: state === 'snapshot' } }),
  )
  const now = Math.floor(Date.now() / 1000)
  let reopens = 0
  const onlyReading = {
    state: 'ok',
    room,
    source: 'private',
    single: true,
    remaining: 42.78,
    observed: now - 25,
    received: now,
    next_at: null,
    valid_until: now + 600,
  }
  const session = await (await page.request.get(site + '/api/session')).json()
  await page.route('**/api/session', (route) => {
    const body = structuredClone(session)
    Object.assign(body.query, {
      private_feed: true,
      public_campuses: [],
      device: state !== 'guest',
      guest_used: deviceReads > 0,
      receipt: deviceReads > 0,
    })
    return route.fulfill({ json: body })
  })
  await page.route('**/api/query/device', (route) => {
    deviceReads++
    return route.fulfill({ json: onlyReading })
  })
  await page.route('**/api/query/device/receipt', (route) => {
    reopens++
    return route.fulfill({ json: onlyReading })
  })
  await page.setViewportSize({ width: 390, height: 812 })
  await page.goto(site + '/?device')
  await button(page, '确认本浏览器').click()
  await expect(page.getByText('BTESTOFFLINE')).toBeVisible()
  state = 'login_window'
  await button(page, '刷新状态').click()
  await expect(page.getByText(/正在等待住户/)).toBeVisible()
  state = 'snapshot'
  await button(page, '刷新状态').click()
  await expect(page.getByText('电量已就绪')).toBeVisible()
  await shot(page, 'device-ready')
  expect(deviceReads).toBe(0)
  await button(page, '查看本次电量').click()
  await expect(page.locator('.watts')).toContainText('42.78')
  await expect(page.getByLabel('宿舍号')).toHaveValue('306')
  await expect(page.getByText(/单次查询已完成/)).toBeVisible()
  await expect(button(page, '登录后继续查询')).toBeVisible()
  await expect(page.getByText(/读数不会发送到邮箱/)).toBeVisible()
  expect(lookups).toBe(0)
  expect(deviceReads).toBe(1)
  await expect(button(page, '查看接入情况')).toContainText('本机专属读数')
  await shot(page, 'device-result')
  await page.reload()
  await page.getByRole('button', { name: /查看上次结果/ }).click()
  await expect(page.locator('.watts')).toContainText('42.78')
  expect(deviceReads).toBe(1)
  expect(lookups).toBe(0)
  expect(reopens).toBe(1)
})

async function signInPreview(page, state) {
  const initial = await (await page.request.get(site + '/api/session')).json()
  await page.route('**/api/session', (route) => {
    const body = structuredClone(initial)
    Object.assign(body.query, { public_campuses: [], ...state() })
    return route.fulfill({ json: body })
  })
}
test('pending school integration gives a clear reason, not an external login or a made-up QR', async ({
  page,
}) => {
  await signInPreview(page, () => ({ school: { state: 'pending' }, device: true, device_inactive: true }))
  const submissions = []
  page.on('request', (r) => {
    if (r.method() === 'POST') submissions.push(r.url())
  })
  await page.goto(site)
  const school = page.getByRole('button', { name: /北邮统一认证/ })
  await expect(school).toContainText('暂未开通')
  await expect(button(page, '本机查电')).toHaveCount(0)
  for (const width of [1366, 390, 320]) {
    await page.setViewportSize({ width, height: 840 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
    await shot(page, 'pending-' + width)
  }
  await school.click()
  await expect(page.getByRole('dialog')).toContainText('暂未允许')
  await expect(page.locator('input[type=password],iframe,canvas')).toHaveCount(0)
  await shot(page, 'pending-dialog')
  await button(page, '使用邮箱登录').click()
  await expect(page.getByLabel('邮箱地址')).toBeVisible()
  expect(submissions).toEqual([])
})

test('school identity returns to the same dorm, leaving email login and guest quota independent', async ({
  page,
}) => {
  let verified = false
  let starts = 0
  let reads = 0
  await signInPreview(page, () => ({
    school: verified
      ? { state: 'verified', expires: Math.floor(Date.now() / 1000) + 300 }
      : { state: 'available' },
  }))
  await page.route('**/api/auth/school', (route) => {
    starts++
    expect(route.request().postDataJSON()).toEqual({})
    verified = true
    return route.fulfill({ json: { url: site + '/?school=verified' } })
  })
  await page.route('**/api/auth/school/forget', (route) => {
    verified = false
    return route.fulfill({ json: { ok: true } })
  })
  await page.route('**/api/query', (route) => {
    reads++
    return route.abort()
  })
  await page.goto(site)
  await choose(page)
  await page.getByRole('button', { name: /北邮统一认证.*前往登录/ }).click()
  const confirmed = page.getByRole('button', { name: /北邮统一认证.*已验证/ })
  await expect(confirmed).toBeVisible()
  await expect(page.getByLabel('宿舍号')).toHaveValue('306')
  await expect(button(page, '邮箱登录')).toBeVisible()
  await expect(page.getByText('访客 · 剩余 1 次')).toBeVisible()
  expect(await page.evaluate(() => sessionStorage.getItem('bp-school-room'))).toBeNull()
  expect(new URL(page.url()).search).toBe('')
  await confirmed.click()
  await button(page, '清除本站认证状态').click()
  await expect(page.getByRole('button', { name: /前往登录/ })).toBeVisible()
  expect(starts).toBe(1)
  expect(reads).toBe(0)
})

test('a provider that requires personal consent starts directly, preserves the room after cancellation, and resumes on return', async ({
  page,
}) => {
  const room = { campus: '西土城', building: '学五楼', floor: 3, number: '306' }
  let attempts = 0,
    results = 0
  await signInPreview(page, () => ({ authorization: true }))
  await page.route('**/api/query', (route) => route.fulfill({ json: { state: 'authorization_required' } }))
  await page.route('**/api/query/authorize', (route) => {
    attempts++
    expect(route.request().postDataJSON()).toEqual({ room, monitor: false })
    return route.fulfill({ json: { url: site + '/?lookup=' + (attempts === 1 ? 'failed' : 'ready') } })
  })
  await page.route('**/api/query/result', (route) => {
    results++
    return route.fulfill({
      json: {
        state: 'ok',
        source: 'authorized',
        room,
        observed: Math.floor(Date.now() / 1000) - 3,
        remaining: 13.47,
      },
    })
  })
  await page.goto(site)
  await choose(page)
  await button(page, '北邮统一认证并查询').click()
  await expect(page.getByText(/查电授权未完成/)).toBeVisible()
  await expect(page.getByLabel('宿舍号')).toHaveValue('306')
  await expect(page.getByText('访客 · 剩余 1 次')).toBeVisible()
  expect(attempts).toBe(1)
  expect(results).toBe(0)
  await button(page, '北邮统一认证并查询').click()
  await expect(page.locator('.watts')).toContainText('13.47')
  expect(attempts).toBe(2)
  expect(results).toBe(1)
  expect(new URL(page.url()).search).toBe('')
  expect(await page.evaluate(() => sessionStorage.getItem('bp-school-room'))).toBeNull()
})
