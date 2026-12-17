import { test, expect, chromium } from '@playwright/test'
import { resolve, join } from 'node:path'
import { readFileSync, writeFileSync, cpSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { readFields } from '../../collector/read.mjs'
const demoHtml =
  '<body><main><span id="building">西土城校区 学五楼</span> · <span id="number">305</span><div><strong id="balance">剩余电量 7.80 度</strong></div><div id="time"></div></main><button id="read">查询电量</button></body>'
const fields = { building: '#building', number: '#number', remaining: '#balance', time: '#time' }
const room = { campus: '西土城', building: '学五楼', number: '305' }
const origin = 'http://127.0.0.1:18766'
const formURL = 'https://app.bupt.edu.cn/buptdf/wap/default/chong'
// Fabricated readings and room. The gift amount deliberately precedes the balance.
const formHTML = `<main>
  <div class="search_top">
    ${[
      ['校区', '西土城'],
      ['公寓', '学五楼'],
      ['楼层', '3楼'],
      ['宿舍', '5-305'],
    ]
      .map(
        ([label, value]) =>
          '<div class="search_list"><span>' +
          label +
          '</span><div class="search_select col">' +
          value +
          '</div></div>',
      )
      .join('')}
  </div>
  <a class="search_btn" href="javascript:void(0)" id="read">查询</a>
  <ul class="info">
    <li><span>剩余赠送电量:</span><span>79度</span></li>
    <li><span>更新时间:</span><span id="time">2025-07-12 08:12:43</span></li>
    <li><span>剩余电量:</span><span id="balance">7.80度</span></li>
  </ul>
  <a class="full_btn">充值</a>
</main>`

test('official form requires unique labels and exact campus, floor and prefixed number', async ({ page }) => {
  await page.route('**/*', (route) =>
    route.fulfill({ contentType: 'text/html; charset=utf-8', body: formHTML }),
  )
  await page.goto(formURL)
  const read = () => page.evaluate(readFields, { fields: { official: true }, room })
  expect(await read()).toEqual({
    status: 'ok',
    remaining: 7.8,
    observed: Date.parse('2025-07-12T00:12:43Z') / 1000,
  })
  for (const [before, after, status] of [
    ['西土城', '沙河', 'room_mismatch'],
    ['学五楼', '学六楼', 'room_mismatch'],
    ['3楼', '13楼', 'room_mismatch'],
    ['5-305', '6-305', 'room_mismatch'],
    ['5-305', '5-1305', 'room_mismatch'],
    ['剩余电量:', '昨日耗电:', 'unavailable'],
    ['剩余赠送电量:', '剩余电量:', 'unavailable'],
    ['7.80度', '88元', 'unavailable'],
    ['>查询<', '>充值<', 'unavailable'],
    ['2025-07-12', '2025-02-31', 'unavailable'],
    ['</main>', '查询次数已达上限</main>', 'limited'],
  ]) {
    await page.setContent(formHTML.replace(before, after))
    expect((await read()).status, after).toBe(status)
  }
})

test('official query rejects stale values, temporary limits and room switches', async ({ page }) => {
  await page.route('**/*', (route) =>
    route.fulfill({ contentType: 'text/html; charset=utf-8', body: formHTML }),
  )
  await page.goto(formURL)
  const config = { fields: { official: true }, room: { ...room, number: '1024' }, update: true }
  const html = formHTML.replace('5-305', '5-1024').replace('3楼', '10楼')
  for (const expected of ['limited', 'room_mismatch', 'unavailable']) {
    await page.setContent(html)
    await page.evaluate((status) => {
      const btn = document.querySelector('#read')
      btn.onclick = () => {
        btn.dataset.clicks = String(Number(btn.dataset.clicks || 0) + 1)
        if (status === 'limited') {
          const toast = document.createElement('div')
          toast.textContent = '今日查询次数已达上限'
          document.body.append(toast)
          setTimeout(() => toast.remove(), 50)
        } else if (status === 'room_mismatch') {
          document.querySelector('.search_list:last-child .search_select').innerText = '5-1025'
          document.querySelector('#time').innerText = '2025-07-12 08:17:00'
        }
      }
    }, expected)
    expect(await page.evaluate(readFields, config)).toEqual({ status: expected })
    expect(await page.locator('#read').getAttribute('data-clicks')).toBe('1')
  }
})

test('page reader with invalid input, quota, binding and refresh', async ({ page }) => {
  await page.setContent(demoHtml)
  await page.locator('#time').evaluate((el) => (el.innerText = '抄表时间 2025-07-12 08:12:43'))
  const read = () => page.evaluate(readFields, { fields, room })
  expect(await read()).toEqual({
    status: 'ok',
    remaining: 7.8,
    observed: Date.parse('2025-07-12T00:12:43Z') / 1000,
  })
  for (const value of ['余额 3.75 元', '—', '0度 2.00元', '昨日用电 3.75 度', '-16', '度']) {
    await page.locator('#balance').evaluate((e, v) => (e.innerText = v), value)
    expect((await read()).status).toBe('unavailable')
  }
  await page.locator('#balance').evaluate((e) => (e.innerText = '0 度'))
  expect((await read()).remaining).toBe(0)
  await page.locator('#number').evaluate((e) => (e.innerText = '1305'))
  expect((await read()).status).toBe('room_mismatch')
  await page.evaluate(() => document.body.append('操作频繁'))
  expect((await read()).status).toBe('limited')
  await page.setContent('<p>请先登录</p>')
  expect((await read()).status).toBe('reauth')
})

for (const mode of ['manual', 'official', 'recent'])
  test('MV3, pairing, query, subscription, revocation · ' + mode, async ({}, testInfo) => {
    const automatic = mode !== 'manual',
      recent = mode === 'recent'
    const number = recent ? '307' : automatic ? '306' : '305'
    const base = resolve('..')
    const env = {
      ...process.env,
      BP_MODE: 'local',
      BP_DATA: process.env.BP_TEST_DB,
      BP_ORIGIN: origin,
      PYTHONUTF8: '1',
    }
    const invite = (name) =>
      execFileSync(
        'python',
        [
          '-m',
          'buptpower',
          'invite',
          '--name',
          name,
          '--campus',
          '西土城',
          '--building',
          '学五楼',
          '--number',
          automatic && name === '同学甲' ? '5-' + number : number,
        ],
        { cwd: base, env, encoding: 'utf8' },
      )
        .trim()
        .split(/\r?\n/)
        .at(-1)
    const driver = invite('同学甲'),
      subscriber = invite('同学乙')
    const dir = testInfo.outputPath('extension')
    cpSync(resolve(base, 'collector'), dir, { recursive: true })
    // Pre-grant test hosts to avoid browser permission dialogs in headless mode.
    const manifest = JSON.parse(readFileSync(join(dir, 'manifest.json'), 'utf8'))
    manifest.host_permissions = ['https://app.bupt.edu.cn/*', 'http://127.0.0.1/*']
    writeFileSync(join(dir, 'manifest.json'), JSON.stringify(manifest))
    const ctx = await chromium.launchPersistentContext('', {
      channel: 'chromium',
      headless: true,
      args: ['--disable-extensions-except=' + dir, '--load-extension=' + dir],
    })
    try {
      const worker = ctx.serviceWorkers()[0] || (await ctx.waitForEvent('serviceworker'))
      const id = worker.url().split('/')[2]
      let clicks = 0
      await ctx.route('**/*', (route) => {
        const url = route.request().url()
        if (url === formURL) {
          return route.fulfill({
            contentType: 'text/html; charset=utf-8',
            body: formHTML.replace('5-305', '5-' + number),
          })
        }
        if (url === 'https://app.bupt.edu.cn/buptdf/test') {
          return route.fulfill({ contentType: 'text/html; charset=utf-8', body: demoHtml })
        }
        if (url.startsWith(origin + '/') || url.startsWith('chrome-extension://')) return route.continue()
        return route.abort()
      })
      const ui = await ctx.newPage()
      await ui.goto(origin)
      const login = async (code) => {
        await ui.getByPlaceholder(/部署者/).fill(code)
        await ui.getByRole('button', { name: '登录', exact: true }).click()
        await expect(ui.locator('.level')).toBeVisible()
      }
      await login(driver)
      await ui.getByRole('button', { name: /采集状态/ }).click()
      await ui.getByText('同意共享并生成配对码').click()
      const pair = await ui.locator('.display-code').innerText()
      const official = await ctx.newPage()
      await official.goto(automatic ? formURL : 'https://app.bupt.edu.cn/buptdf/test')
      if (recent)
        await official.locator('#time').evaluate((el) => {
          el.innerText = new Date(Date.now() + 28800000).toISOString().slice(0, 19).replace('T', ' ')
        })
      await official.exposeFunction('countClick', () => {
        clicks++
      })
      await official.evaluate((automatic) => {
        document.getElementById('read').onclick = () => {
          window.countClick()
          document.getElementById('balance').innerText = automatic ? '7.25度' : '剩余电量 7.25 度'
          if (automatic)
            document.getElementById('time').innerText = new Date(Date.now() + 28800000)
              .toISOString()
              .slice(0, 19)
              .replace('T', ' ')
        }
      }, automatic)
      const popup = await ctx.newPage()
      await popup.goto('chrome-extension://' + id + '/popup.html')
      await popup.fill('#origin', origin)
      await popup.fill('#code', pair)
      await popup.click('#pair')
      await expect(popup.locator('#room')).toContainText(number)
      const tabId = await worker.evaluate(
        async () => (await chrome.tabs.query({ url: 'https://app.bupt.edu.cn/*' }))[0].id,
      )
      const send = (m) => popup.evaluate((payload) => chrome.runtime.sendMessage(payload), m)
      expect((await send({ type: 'attach', tab: tabId })).result.official).toBe(automatic)
      await popup.reload()
      if (automatic) await expect(popup.locator('#auto')).toBeVisible()
      if (!automatic)
        for (const [key, selector] of Object.entries({ ...fields, time: null, query: '#read' })) {
          if (!selector) continue
          const pending = send({ type: 'pick', tab: tabId, key })
          await official.getByText(/单击选择/).waitFor()
          await official.locator(selector).click()
          expect(await pending).toHaveProperty('result')
        }
      await popup.click('#preview')
      await expect(popup.locator('#reading')).toContainText('7.8')
      expect(clicks).toBe(0)
      await popup.click('#enable')
      await expect(popup.locator('#health')).toContainText('已上传', { timeout: 12000 })
      expect(clicks).toBe(recent ? 0 : 1)
      await ui.reload()
      await expect(ui.locator('.level')).toContainText(recent ? '7.80' : '7.25')
      await ui.getByRole('button', { name: '我的账户' }).click()
      await ui.getByText('退出登录').click()
      await login(subscriber)
      await expect(ui.locator('.level')).toContainText(recent ? '7.80' : '7.25')
      await ui.getByRole('button', { name: '站内消息', exact: true }).click()
      await expect(ui.getByText('宿舍电量偏低', { exact: true })).toBeVisible()
      await popup.click('#disconnect')
      await expect(popup.locator('#setup')).toBeVisible()
    } finally {
      await ctx.close()
    }
  })
