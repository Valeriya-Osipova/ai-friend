const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const origin='http://127.0.0.1:8011'

async function run(browser,width){
  const page=await browser.newPage({viewport:{width,height:width===390?844:800}})
  page.setDefaultTimeout(6000)
  assert.equal((await (await page.request.get(origin+'/api/health')).json()).mode,'demo')
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url())
    await route.fulfill({response:await route.fetch({url:origin+url.pathname+url.search})})
  })
  await page.goto('http://127.0.0.1:5173')
  for(const id of ['mark','sofia']){
    await page.locator('nav button:has(.'+id+')').click()
    const chat=page.locator('.conversation')
    await chat.locator('.art img[src*="/'+id+'/base.png"]').waitFor()
    await chat.locator('.facts .mood').waitFor()
    const input=chat.locator('.composer textarea')
    async function send(text){
      const count=await chat.locator('article.assistant').count()
      await input.fill(text)
      await input.press('Enter')
      await chat.locator('article.assistant').nth(count).waitFor()
      await chat.locator('.feed[aria-busy=false]').waitFor()
    }
    await send('Как твои дела?')
    await send('Расскажи о себе')
    await input.blur()
    await chat.locator('.art img').evaluateAll(imgs=>Promise.all(imgs.map(img=>img.decode())))
    await page.mouse.move(1,1)
    await page.screenshot({path:'.tools/'+id+width+'.png'})
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth && document.documentElement.scrollHeight<=innerHeight))
    await chat.locator('.menu').click()
    await chat.locator('aside.show .open-memory').waitFor()
    await chat.locator('.close').click()
    if(width===1440){
      await send('Ты идиот')
      await chat.locator('.art img.shown[src$="angry.png"]').waitFor()
      await send('Извини, я был неправ')
      await chat.locator('.art img.shown[src$="happy.png"]').waitFor()
    }
  }
  await page.waitForLoadState('networkidle')
  await page.close()
  console.log(width,'ok')
}
async function checkFallback(browser){
  const page=await browser.newPage({viewport:{width:1024,height:768},reducedMotion:'reduce'})
  page.setDefaultTimeout(6000)
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url())
    const response=await route.fetch({url:origin+url.pathname+url.search})
    if(url.pathname.endsWith('/life')){
      const json=await response.json()
      Object.assign(json.emotions,{current_emotion:'sad',immediate_reaction:null,reaction_label:null,mood_label:'Немного грустно'})
      await route.fulfill({response,json})
    }else await route.fulfill({response})
  })
  await page.route('**/characters/mark/sad.png',route=>route.abort())
  const failed=page.waitForEvent('requestfailed',{predicate:r=>r.url().endsWith('/mark/sad.png')})
  await page.goto('http://127.0.0.1:5173')
  await page.locator('.art img.shown[src$="/sofia/sad.png"]').waitFor()
  await page.locator('nav button:has(.mark)').click()
  await failed
  await page.locator('.conversation .scene [data-emotion=sad]').waitFor()
  const base=page.locator('.art img[src$="/mark/base.png"]')
  await base.evaluate(img=>img.decode())
  assert.equal(await page.locator('.art .shown').count(),0)
  assert.equal(await base.evaluate(img=>getComputedStyle(img).transitionDuration),'0s')
  await page.waitForLoadState('networkidle')
  await page.close()
}
;(async()=>{
 const browser=await chromium.launch({channel:'msedge'})
 try{
   for(const width of [390,1024,1440])await run(browser,width)
   await checkFallback(browser)
 }
 finally{await browser.close()}
})()
