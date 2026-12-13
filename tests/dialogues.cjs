const {chromium} = require('playwright')
const assert = require('node:assert/strict')

async function check(browser,width){
  const page = await browser.newPage({viewport:{width,height:844}})
  page.setDefaultTimeout(6000)
  assert.equal((await (await page.request.get('http://127.0.0.1:8011/api/health')).json()).mode,'demo')
  const mobile = width===390
  let release
  const pause = new Promise(resolve=>{release=resolve})
  let delay=true, drop=true
  await page.route('**/api/**',async route=>{
    const req=route.request()
    const url=req.url().replace('5173','8011')
    const response=await route.fetch({url})
    if(req.method()==='POST' && url.includes('/sofia/') && delay){
      delay=false
      await pause
    } else if(req.method()==='POST' && url.includes('/mark/') && drop){
      drop=false
      return route.abort()
    }
    await route.fulfill({response})
  })
  await page.goto('http://127.0.0.1:5173')
  const chat=page.locator('.conversation')
  const input=chat.locator('textarea')
  async function select(name,first=false){
    if(mobile&&!first) await chat.locator('.back').click()
    await page.locator('nav button').filter({hasText:name}).click()
    await chat.locator('.mode').filter({hasText:'Демо'}).waitFor()
    await chat.locator('header b:visible').filter({hasText:name}).waitFor()
  }
  await select('София',true)
  if(mobile){
    await chat.locator('header .mobile:not(.back)').click()
    await chat.locator('aside.show').waitFor()
    await chat.locator('aside button').click()
  } else assert(await chat.locator('aside').isVisible())
  await input.fill('Привет!')
  await input.press('Enter')
  await chat.locator('[role=status]').waitFor()
  await input.fill('только для Софии')
  await select('Марк')
  assert.equal(await input.inputValue(),'')
  const count=await chat.locator('article').count()
  await chat.getByText('Все реплики').click()
  await chat.getByText('Чем ты увлекаешься?',{exact:true}).last().click()
  await input.press('Enter')
  await chat.getByText('Повторить').waitFor()
  release()
  await page.locator('nav .preview small').first().filter({hasText:'площади'}).waitFor({state:'attached'})
  assert(!(await chat.innerText()).includes('снимки с площади'))
  await chat.getByText('Повторить').click()
  await chat.locator('article').nth(count+1).waitFor()
  assert.equal(await chat.locator('article').count(),count+2)
  assert((await chat.locator('article').last().innerText()).includes('электрогитара'))
  await input.fill('черновик Марка')
  await select('София')
  assert.equal(await input.inputValue(),'только для Софии')
  assert((await chat.locator('article').last().innerText()).includes('снимки с площади'))
  await select('Марк')
  await page.reload()
  await chat.locator('header b:visible').filter({hasText:'Марк'}).waitFor()
  assert.equal(await input.inputValue(),'черновик Марка')
  await input.press('Shift+Enter')
  assert((await input.inputValue()).includes('\n'))
  await input.fill('я'.repeat(4001))
  assert(await chat.locator('.composer button').isDisabled())
  await input.fill('я'.repeat(4000))
  await input.press('Enter')
  await chat.locator('article').nth(count+3).waitFor()
  assert(await page.evaluate(()=>[document.documentElement,document.querySelector('.conversation .feed')].every(e=>e.scrollWidth<=e.clientWidth)))
  console.log(width,'ok')
  await page.close()
}

;(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try { for(const width of [390,1440]) await check(browser,width) }
  finally {await browser.close()}
})()
