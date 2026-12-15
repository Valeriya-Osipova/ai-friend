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
  let legacy=false
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url())
    const response=await route.fetch({url:origin+url.pathname+url.search})
    if(legacy&&url.pathname.endsWith('/life')){
      const json=await response.json()
      Object.assign(json.emotions,{reaction_duration_ms:6000,immediate_reaction:null,reaction_label:null})
      return route.fulfill({response,json})
    }
    await route.fulfill({response})
  })
  await page.goto('http://127.0.0.1:5173')
  const chat=page.locator('.conversation')
  const input=chat.locator('.composer textarea').first()
  const profile=chat.locator('aside')
  const mem=profile.locator('.memories')
  const mobile=width===390
  const get=async path=>(await fetch(origin+'/api/characters/sofia/'+path)).json()
  async function select(name,first=false){
    await page.locator('nav').getByRole('button',{name:new RegExp('^'+name)}).click()
    await chat.locator('.intro h1').filter({hasText:name}).waitFor()
    await chat.locator('.mode').filter({hasText:'Демо'}).waitFor({state:'attached'})
    await chat.locator('p:has-text("Загрузка…")').first().waitFor({state:'hidden'})
  }
  async function show(){
    await chat.locator('.menu').click()
    const toggle=mem.locator('.open-memory')
    if(await toggle.getAttribute('aria-expanded')==='false')await toggle.click()
  }
  async function close(){
    await profile.locator('.close').click()
  }
  async function send(text){
    const messages=chat.locator('article.assistant')
    const count=await messages.count()
    await input.fill(text)
    await input.press('Enter')
    await messages.nth(count).waitFor()
    await chat.locator('.feed[aria-busy=false]').first().waitFor()
    return messages.last().innerText()
  }
  await select('Марк',true)
  await input.fill('Расскажи про свои увлечения')
  const started=Date.now()
  await input.press('Enter')
  await chat.locator('.typing span').nth(2).waitFor()
  assert.equal(await chat.locator('article.assistant').count(),0)
  await chat.locator('article.assistant').first().waitFor()
  assert(Date.now()-started>=780)
  await chat.locator('.feed[aria-busy=false]').first().waitFor()
  const parts=chat.locator('article.assistant')
  const before=await parts.count()
  await input.fill('Как думаешь, у меня получится найти новую работу?')
  await input.press('Enter')
  for(let i=0;i<3;i++){
    await chat.locator('.typing').waitFor()
    await parts.nth(before+i).waitFor()
    assert.equal(await parts.count(),before+i+1)
  }
  await chat.locator('.feed[aria-busy=false]').waitFor()
  await send('У тебя обязательно получится записать альбом')
  await send('Ты очень талантливый')
  const reaction=chat.locator('.facts .mood:visible')
  assert.equal(await reaction.getAttribute('data-emotion'),'embarrassed')
  await page.screenshot({path:'.tools/emotions-'+width+'.png'})
  await select('София')
  assert.equal(await reaction.getAttribute('data-emotion'),'happy')
  await send('Ты идиот')
  assert.equal(await reaction.getAttribute('data-emotion'),'angry')
  await page.reload()
  await select('София')
  await chat.locator('.facts .mood:visible[data-emotion=angry]').waitFor()
  await send('Как твои дела?')
  assert.equal(await reaction.getAttribute('data-emotion'),'angry')
  await send('Извини, я был неправ')
  for(const name of ['Марк','София']){
    await select(name)
    legacy=name==='Марк'
    for(const [text,state] of [['Ты очень талантливый','embarrassed'],['Ты идиот','angry'],['Извини','happy']]){
      await send(text)
      await chat.locator('.art img.shown[src$="/'+state+'.png"]').waitFor()
      if(legacy)await chat.getByText(/Перезапустите API/).waitFor()
      assert.equal(await reaction.getAttribute('data-emotion'),state)
    }
  }
  await chat.locator('.menu').click()
  await page.screenshot({path:'.tools/profile-'+width+'.png'})
  console.log(width,'ok')
  await page.waitForLoadState('networkidle')
  await page.close()
  await stop()
}

;(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try { for(const w of [390,1440])await run(browser,w) }
  finally {await browser.close();await stop()}
})()
