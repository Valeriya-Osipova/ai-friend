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
  await select('София',true)
  await send('Мою собаку зовут Луна')
  await show()
  await mem.getByText('Луна',{exact:true}).waitFor()
  await mem.getByText('Источник',{exact:true}).click()
  await mem.locator('blockquote').filter({hasText:'Мою собаку зовут Луна'}).waitFor()
  await close()
  for(let i=0;i<13;i++)await send('Привет!')
  console.log(width,'1–4 ok')
  await page.waitForLoadState('networkidle')
  await page.goto('about:blank')
  await stop()
  await start(db)
  await page.goto('http://127.0.0.1:5173')
  await chat.locator('article.assistant').nth(13).waitFor()
  assert((await send('Как зовут мою собаку?')).includes('Луна'))
  const last=async()=> (await get('messages')).at(-1).id
  assert.equal((await get('messages/'+await last()+'/memories')).length,1)
  await select('Марк')
  assert((await send('Как зовут мою собаку?')).includes('не знаю'))
  console.log(width,'5–10 ok')
  await select('София')
  await send('Я ошиблась, её зовут Лина')
  await show()
  await mem.getByText('Лина',{exact:true}).waitFor()
  assert.equal(await mem.getByText('Луна',{exact:true}).count(),0)
  await close()
  assert((await send('Как зовут мою собаку?')).includes('Лина'))
  await show()
  await mem.getByText('Удалить',{exact:true}).click()
  await mem.getByText('Воспоминаний пока нет').waitFor()
  await close()
  assert((await send('Как зовут мою собаку?')).includes('не знаю'))
  assert.deepEqual(await get('messages/'+await last()+'/memories'),[])
  await send('Меня зовут Вера')
  await show()
  await mem.getByText('Вера',{exact:true}).waitFor()
  await mem.locator('select').selectOption('personal')
  await mem.locator('input').fill('вер')
  await mem.getByText('Изменить').click()
  await mem.locator('textarea').fill('Нина')
  await mem.getByText('Сохранить').click()
  await mem.getByText('Изменения сохранены').waitFor()
  await mem.locator('input').fill('')
  await mem.getByText('Нина',{exact:true}).waitFor()
  const before=await get('messages')
  await mem.getByText('Очистить всю память').click()
  await mem.getByText('Память очищена').waitFor()
  assert.deepEqual(await get('memories'),[])
  assert.deepEqual(await get('messages'),before)
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  console.log(width,'11–17 ok, preserved',before.length)
  await page.close()
  await stop()
}

;(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try { for(const w of [390,1440])await run(browser,w) }
  finally {await browser.close();await stop()}
})()
