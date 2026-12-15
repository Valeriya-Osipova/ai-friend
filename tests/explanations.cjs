// Run with Vite on 5173. All API traffic is redirected to an isolated demo worker.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const {mkdtempSync}=require('node:fs')
const {tmpdir}=require('node:os')
const {join,resolve}=require('node:path')
const {once}=require('node:events')
const python=resolve(process.env.TEST_PYTHON || 'backend/.venv/Scripts/python.exe')
const script=`import sys,uvicorn
from pathlib import Path
from main import create_app
import news
news.download=lambda _: b""
from providers import DemoProvider
import time
class SlowDemo(DemoProvider):
    def generate(self,ctx):
        if ctx.history[-1]["content"]=="Привет!":
            time.sleep(3)
        return super().generate(ctx)
uvicorn.run(create_app(Path(sys.argv[1]), SlowDemo()),host="127.0.0.1",port=0,access_log=False)`
let origin,worker
async function start(db){
  worker=spawn(python,['-c',script,db],{cwd:'backend',windowsHide:true})
  origin=await new Promise((ok,fail)=>{
    worker.on('error',fail)
    worker.on('exit',()=>fail(new Error('Demo worker stopped')))
    worker.stderr.on('data',data=>{
      const match=data.toString().match(/http:\/\/127\.0\.0\.1:\d+/)
      if(match)ok(match[0])
    })
  })
  assert.equal((await (await fetch(origin+'/api/health')).json()).mode,'demo')
}
async function stop(){
  if(worker && worker.exitCode===null && !worker.killed){
    const done=once(worker,'exit')
    worker.kill()
    await done
  }
}
async function run(browser){
  const db=join(mkdtempSync(join(tmpdir(),'explain-demo-')),'chat.db')
  await start(db)
  const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'})
  page.setDefaultTimeout(9000)
  page.on('dialog',d=>d.accept())
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  let legacy=false, emotion=null, pause=false
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url())
    const response=await route.fetch({url:origin+url.pathname+url.search}).catch(e=>{
      if(!pause)throw e
    })
    if(!response)return
    if(legacy&&url.pathname.endsWith('/explanation'))return route.fulfill({json:null})
    if(emotion&&url.pathname.endsWith('/life')){
      const json=await response.json()
      Object.assign(json.emotions,{current_emotion:emotion,immediate_reaction:null,reaction_label:null})
      return route.fulfill({response,json})
    }
    if(!page.isClosed())await route.fulfill({response}).catch(e=>{if(!pause)throw e})
  })
  const home='http://127.0.0.1:5173'
  await page.goto(home)
  const chat=page.locator('.conversation'), input=chat.locator('textarea').first()
  const answers=chat.locator('article.assistant'), info=chat.locator('.info')
  const panel=page.locator('dialog.explanation')
  const idle=()=>chat.locator('.feed[aria-busy=false]').waitFor()
  const submit=async text=>{await input.fill(text);await input.press('Enter')}
  async function send(text){
    const count=await answers.count()
    await submit(text)
    await answers.nth(count).waitFor()
    await idle()
    return answers.last().evaluate(a=>a.firstChild.textContent)
  }
  async function layout(selector){
    const item=page.locator(selector).first()
    await item.waitFor()
    assert(await item.evaluate(n=>n.scrollWidth<=n.clientWidth+1),selector)
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  }
  async function shot(name){
    await page.screenshot({path:'.tools/44-'+name+'-'+page.viewportSize().width+'.png'})
  }
  await page.locator('nav button:has(.sofia)').click()
  await chat.locator('.intro h1').filter({hasText:'София'}).waitFor()
  await send('Мою собаку зовут Луна')
  const fact=await info.count()
  await send('Как зовут мою собаку?')
  await info.nth(fact).click()
  await panel.getByText('Луна',{exact:true}).waitFor()
  const original=await panel.innerText()
  await page.goto('about:blank')
  await stop()
  await start(db)
  await page.goto(home)
  await info.nth(fact).click()
  await panel.getByText('Луна',{exact:true}).waitFor()
  assert.equal(await panel.innerText(),original)
  await page.keyboard.press('Escape')
  assert((await send('Как зовут мою собаку?')).includes('Луна'))
  await send('Ты очень талантливая')
  await chat.locator('.art .shown[src$="embarrassed.png"]').waitFor()
  await chat.locator('.menu').click()
  await chat.locator('.life').getByText('+1 день').click()
  await chat.locator('.life details p strong').first().waitFor({state:'attached'})
  await chat.locator('.close').click()
  assert((await send('Что у тебя нового?')).includes('Анной'))
  await send('Какие последние новости?')
  const card=chat.locator('.news').first()
  await card.getByText(/Архив/).waitFor()
  const link=card.locator('a')
  const popup=page.waitForEvent('popup')
  await link.click()
  const external=await popup
  assert.equal(new URL(external.url()).hostname,'www.20minutos.es')
  await external.close()
  await card.getByText('Обсудить').click()
  await chat.locator('.news').nth(1).waitFor()
  await idle()
  const article=(await info.count())-1
  const question='Расскажи о себе'
  const first=await send(question)
  await send('Отвечай покороче')
  assert((await send(question)).length<first.length)
  await info.last().click()
  await panel.getByText(/ниже обычного/).waitFor()
  await page.keyboard.press('Escape')
  console.log('restart, memory, emotion, story, archive, link, style ok')
  for(const width of [390,768,1024,1440]){
    await page.setViewportSize({width,height:844})
    await layout('.conversation .feed')
    await chat.locator('.facts .mood').waitFor()
    await shot('chat')
    await card.scrollIntoViewIfNeeded()
    await layout('.conversation .news')
    await shot('news')
    await info.nth(article).click()
    await panel.locator('a').first().waitFor()
    await layout('dialog.explanation')
    await shot('why')
    await page.keyboard.press('Escape')
    await chat.locator('.menu').click()
    await layout('aside.show')
    await chat.locator('aside.show').evaluate(n=>n.scrollTop=0)
    await shot('profile')
    const prefs=chat.locator('.communication')
    if(!await prefs.locator('details').evaluate(d=>d.open))await prefs.locator('summary').click()
    await prefs.getByText(/По вашей просьбе/).scrollIntoViewIfNeeded()
    await layout('aside.show .communication')
    await shot('adapt')
    const mem=chat.locator('.memories')
    const toggle=mem.locator('.open-memory')
    if(await toggle.getAttribute('aria-expanded')==='false')await toggle.click()
    await mem.getByText('Луна',{exact:true}).scrollIntoViewIfNeeded()
    await layout('aside.show .memories')
    await shot('memory')
    await chat.locator('.close').click()
    console.log(width,'ok')
  }
  await chat.locator('.menu').click()
  await chat.getByText('Сбросить адаптацию').click()
  await chat.locator('.communication').getByText(/Длина ответов · 65%/).waitFor()
  await chat.locator('.close').click()
  assert.equal(await send(question),first)
  legacy=true
  await info.last().click()
  await panel.getByText(/контекст не сохранён/).waitFor()
  await page.keyboard.press('Escape')
  legacy=false
  pause=true
  const before=await answers.count()
  await submit('Привет!')
  await chat.locator('.typing').waitFor()
  const messages=origin+'/api/characters/sofia/messages'
  assert.equal((await (await fetch(messages)).json()).at(-1).status,'pending')
  await page.reload()
  await answers.nth(before).waitFor()
  pause=false
  await idle()
  assert.equal(await answers.count(),before+1)
  await chat.locator('.facts .mood').waitFor()
  assert.equal(await chat.getByText('Повторить обновление').count(),0)
  for(const key of ['sofia','mark']){
    await page.locator('nav button:has(.'+key+')').click()
    for(emotion of ['neutral','happy','excited','sad','angry','tired','anxious','embarrassed']){
      await page.reload()
      await chat.locator('.facts [data-emotion="'+emotion+'"]').waitFor()
      const image=chat.locator('.art img[src$="/'+key+'/'+(emotion==='neutral'?'base':emotion)+'.png"]')
      await image.evaluate(img=>img.decode())
      if(emotion!=='neutral')await chat.locator('.art .shown[src$="/'+emotion+'.png"]').waitFor()
      else assert.equal(await chat.locator('.art .shown').count(),0)
    }
  }
  assert.deepEqual(errors,[])
  console.log('reset, legacy, reload, portraits ok')
  await page.close()
}
;(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try{await run(browser)}finally{await browser.close();await stop()}
})()
