// Run against the temporary DemoProvider on 8011 and Vite on 5173.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')

async function check(browser,width){
  const page=await browser.newPage({viewport:{width,height:844},serviceWorkers:'block'})
  const origin='http://127.0.0.1:8011'
  assert.equal((await (await page.request.get(origin+'/api/health')).json()).mode,'demo')
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url())
    const response=await route.fetch({url:origin+url.pathname+url.search})
    await route.fulfill({response})
  })
  page.on('dialog',dialog=>dialog.accept())
  await page.goto('http://127.0.0.1:5173')
  await page.locator('nav button').filter({hasText:'София'}).click()
  const chat=page.locator('.conversation')
  await chat.locator('.mode').filter({hasText:'Демо'}).waitFor({state:'attached'})
  const composer=chat.getByRole('textbox',{name:'Сообщение',exact:true})
  const answers=chat.locator('article.assistant')
  async function send(text){
    const count=await answers.count()
    await composer.fill(text)
    await composer.press('Enter')
    await answers.nth(count).waitFor()
    return answers.last().evaluate(a=>a.firstChild.textContent)
  }
  const question='Расскажи о себе'
  const first=await send(question)
  await send('Отвечай покороче')
  assert((await send(question)).length<first.length)
  const rating=answers.last().locator('.rating')
  await rating.getByLabel('Не нравится',{exact:true}).click()
  await rating.locator('select').selectOption('questions')
  await rating.locator('select option[value="questions"]:checked').waitFor({state:'attached'})
  await rating.getByLabel('Не нравится',{exact:true}).click()
  await rating.locator('select').waitFor({state:'detached'})
  await chat.locator('.menu').click()
  const panel=chat.locator('.communication')
  await panel.locator('summary').click()
  const reset=page.waitForResponse(r=>r.request().method()==='DELETE'&&r.url().endsWith('/adaptation'))
  await panel.getByText('Сбросить адаптацию').click()
  assert((await reset).ok())
  await panel.getByText(/Длина ответов · 65%/).waitFor()
  assert.equal(await panel.locator('input[type=range]').first().inputValue(),'0.65')
  await chat.getByRole('button',{name:'Закрыть',exact:true}).click()
  assert.equal(await send(question),first)
  await page.waitForLoadState('networkidle')
  await page.close()
}

;(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try{for(const width of [390,1440])await check(browser,width)}
  finally{await browser.close()}
})()
