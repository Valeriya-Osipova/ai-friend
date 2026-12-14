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
from providers import DemoProvider
uvicorn.run(create_app(Path(sys.argv[1]), DemoProvider()),host="127.0.0.1",port=0,access_log=False)`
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
async function run(browser,width){
  const db=join(mkdtempSync(join(tmpdir(),'memory-demo-')),'chat.db')
  await start(db)
  const page=await browser.newPage({viewport:{width,height:844},serviceWorkers:'block'})
  page.setDefaultTimeout(7500)
  page.on('dialog',d=>d.accept())
  page.on('pageerror',e=>console.error(e.message))
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url())
    const response=await route.fetch({url:origin+url.pathname+url.search})
    await route.fulfill({response})
  })
  await page.goto('http://127.0.0.1:5173')
  const chat=page.locator('.conversation')
  const input=chat.locator('textarea').first()
  const profile=chat.locator('aside')
  const mem=profile.locator('.memories')
  const mobile=width===390
  const get=async path=>(await fetch(origin+'/api/characters/sofia/'+path)).json()
  async function select(name,first=false){
    if(mobile&&!first)await chat.locator('.back').click()
    await page.locator('nav button b').getByText(name,{exact:true}).or(page.locator('nav b').filter({hasText:name})).first().click()
    await chat.locator('header b:visible').filter({hasText:name}).waitFor()
    await chat.locator('.mode').filter({hasText:'Демо'}).waitFor()
    await chat.locator('p:has-text("Загрузка…")').first().waitFor({state:'hidden'})
  }
  async function show(){
    if(mobile)await chat.locator('header .mobile:not(.back)').click()
    const toggle=mem.locator('.open-memory')
    if(await toggle.getAttribute('aria-expanded')==='false')await toggle.click()
  }
  async function close(){
    if(mobile)await profile.locator('button.mobile').click()
  }
  async function send(text){
    const messages=chat.locator('article.assistant')
    const count=await messages.count()
    await input.fill(text)
    await input.press('Enter')
    await messages.nth(count).waitFor()
    return messages.last().innerText()
  }
  for(const name of ['София','Марк']){
    await select(name,name==='София')
    if(mobile)await chat.locator('header .mobile:not(.back)').click()
    const life=profile.locator('.life')
    await life.locator('summary').click()
    await life.getByText('Пока нет событий').waitFor()
    await life.getByText('+1 день').click()
    await life.locator('details p strong').waitFor()
    await close()
    assert((await send('Что у тебя нового?')).includes(name==='София'?'Анной':'Лёша'))
    if(mobile)await chat.locator('header .mobile:not(.back)').click()
    await life.getByText('+7 дней').click()
    await life.getByText(/завершена/).waitFor()
    assert.equal(await life.locator('details p').count(),7)
    await close()
  }
  await page.goto('about:blank')
  await stop()
  await start(db)
  for(const key of ['sofia','mark']){
    const life=await (await fetch(origin+'/api/characters/'+key+'/life')).json()
    assert(life.complete && life.events.length===7)
  }
  console.log(width,'ok')
  await page.close()
  await stop()
}

;(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try { for(const w of [390,1440])await run(browser,w) }
  finally {await browser.close();await stop()}
})()
