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
  const input=chat.locator('.composer textarea')
  async function select(name,first=false){
    await page.locator('nav button').filter({hasText:name}).click()
    await chat.locator('.mode').filter({hasText:'Демо'}).waitFor({state:'attached'})
    await chat.locator('.intro h1').filter({hasText:name}).waitFor()
  }
  await select('София',true)
  {
    await chat.locator('.menu').click()
    await chat.locator('aside.show').waitFor()
    await chat.getByRole('button', { name: 'Закрыть', exact: true }).click()
  }
  await input.fill('В субботу играла в футбол, мы выиграли!')
  await input.press('Enter')
  await chat.locator('[role=status]').waitFor()
  await input.fill('только для Софии')
  await select('Марк')
  assert.equal(await input.inputValue(),'')
  const count=await chat.locator('article').count()
  await chat.getByRole('button',{name:'Готовые реплики'}).click()
  await chat.getByText('Чем ты увлекаешься?',{exact:true}).last().click()
  await input.press('Enter')
  await chat.getByText('Повторить').waitFor()
  release()
  await page.locator('nav .preview small').first().filter({hasText:'поздравляю'}).waitFor({state:'attached'})
  assert(!(await chat.locator('.feed').innerText()).includes('А на какой позиции ты играешь?'))
  await chat.getByText('Повторить').click()
  await chat.locator('article').nth(count+1).waitFor()
  assert.equal(await chat.locator('article').count(),count+2)
  assert((await chat.locator('article').last().innerText()).includes('электрогитара'))
  await input.fill('черновик Марка')
  await select('София')
  assert.equal(await input.inputValue(),'только для Софии')
  assert((await chat.locator('article').last().innerText()).includes('А на какой позиции ты играешь?'))
  assert((await chat.locator('article').nth(-2).innerText()).includes('поздравляю'))
  await select('Марк')
  await input.fill('Как думаешь, у меня получится найти новую работу?')
  await input.press('Enter')
  await chat.locator('article').nth(count+5).waitFor()
  const checkParts=async()=>{
    const bubbles=await chat.locator('article.assistant').evaluateAll(items=>items.map(el=>el.firstChild.textContent))
    assert.deepEqual(bubbles.slice(-3).map(s=>s.split('Марк ·')[0].trim()),
      ['думаю да','а ты давно ищешь?','мне тоже скоро придётся, пока вообще не представляю как'])
    assert.equal(await chat.locator('article').count(),count+6)
    const lastThree=chat.locator('article.assistant')
    assert.equal(await lastThree.nth(-3).locator('.info').count(),0)
    assert.equal(await lastThree.nth(-2).locator('.info').count(),0)
    assert.equal(await lastThree.last().locator('.info').count(),1)
  }
  await checkParts()
  await input.fill('черновик Марка')
  await page.reload()
  await chat.locator('.intro h1').filter({hasText:'Марк'}).waitFor()
  assert.equal(await input.inputValue(),'черновик Марка')
  await checkParts()
  await input.press('Shift+Enter')
  assert((await input.inputValue()).includes('\n'))
  await input.fill('я'.repeat(4001))
  assert(await chat.getByRole('button',{name:'Отправить'}).isDisabled())
  await input.fill('я'.repeat(4000))
  await input.press('Enter')
  await chat.locator('article').nth(count+7).waitFor()
  assert(await page.evaluate(()=>[document.documentElement,document.querySelector('.conversation .feed')].every(e=>e.scrollWidth<=e.clientWidth)))
  console.log(width,'ok')
  await page.waitForLoadState('networkidle')
  await page.close()
}

;(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try { for(const width of [390,1440]) await check(browser,width) }
  finally {await browser.close()}
})()
