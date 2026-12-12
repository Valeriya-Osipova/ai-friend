import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowUp, Camera, ChevronDown, MapPin, X } from 'lucide-react'
import './style.css'

type Character = {name:string, city:string, country:string, age:number, job:string, bio:string, suggestions:string[]}
type Send = {text:string, client_message_id:string}
type Message = Send & {id:number, author:string, created_at:string, status:string, error:string|null}

async function api<T>(path:string, body?:Send):Promise<T> {
  const res = await fetch('/api/'+path, body && {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  })
  if (!res.ok) {
    const detail = (await res.json().catch(()=>({})))?.detail
    throw new Error(typeof detail==='string' ? detail : 'Сервер недоступен')
  }
  return res.json()
}

function App(){
  const [person,setPerson] = useState<Character>()
  const [rows,setRows] = useState<Message[]>([])
  const [draft,setDraft] = useState('')
  const [busy,setBusy] = useState(false)
  const [failure,setFailure] = useState<{message:string, retry?:Send}>()
  const [more,setMore] = useState(false)
  const [open,setOpen] = useState(false)
  const feed = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const pending = rows.some(m=>m.status==='pending')
  const demo = !!person?.suggestions.length
  const bottom = ()=>requestAnimationFrame(()=>{
    if(feed.current) feed.current.scrollTop=feed.current.scrollHeight
  })

  async function load(before?:number){
    try {
      const [profile,page] = await Promise.all([
        api<Character>('character'),api<Message[]>('messages'+(before?'?before='+before:''))
      ])
      setPerson(profile)
      const height = feed.current?.scrollHeight || 0
      setRows(prev=>before?[...page,...prev]:page)
      setMore(page.length===50)
      setFailure(undefined)
      if(before) requestAnimationFrame(()=>{
        if(feed.current) feed.current.scrollTop=feed.current.scrollHeight-height
      })
      else bottom()
    } catch { setFailure({message:'Не удалось загрузить чат. Проверьте соединение.'}) }
  }
  useEffect(()=>{void load()},[])
  useEffect(()=>{
    if(pending&&!busy){
      const timer=setTimeout(()=>void load(),1500)
      return ()=>clearTimeout(timer)
    }
  },[rows,busy])

  async function send(item:Send){
    if(busy||pending||!person||!item.text) return
    const {text,client_message_id}=item
    setBusy(true)
    setFailure(undefined)
    setRows(prev=>prev.some(m=>m.client_message_id===client_message_id)?
      prev.map(m=>m.client_message_id===client_message_id?{...m,status:'pending',error:null}:m):
      [...prev,{text,client_message_id,id:-1,status:'pending',author:'user',created_at:new Date().toISOString(),error:null}])
    bottom()
    try {
      const pair=await api<Message[]>('messages',{text,client_message_id})
      setRows(prev=>[...prev.filter(m=>m.client_message_id!==client_message_id),...pair].sort((a,b)=>a.id-b.id))
    } catch(e){
      setRows(prev=>prev.map(m=>m.client_message_id===client_message_id?{...m,status:'failed'}:m))
      setFailure({message:e instanceof Error && !(e instanceof TypeError)?e.message:'Связь прервалась.', retry:item})
    } finally {setBusy(false); bottom(); input.current?.focus()}
  }
  function submit(text=draft){
    if(!text.trim()||busy||pending||!person||failure||Array.from(text).length>4000) return
    setDraft('')
    void send({text:text.trim(),client_message_id:crypto.randomUUID()})
  }
  const avatar=<span className="avatar">С</span>
  const identity=<>{avatar}<span><b>{person?.name||'…'}</b><small>{person?.city} · AI-персонаж</small></span></>
  const tooLong=Array.from(draft).length>4000
  return <main onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}>
    <section>
      <header>
        <div className="desktop">{identity}</div>
        <button className="mobile" onClick={()=>setOpen(!open)} aria-expanded={open}>{identity}<ChevronDown size={16}/></button>
        {person&&<span className="mode">{demo?'Демо без нейросети':'OpenAI'}</span>}
      </header>
      <div className="feed" ref={feed} role="log">
        {more&&<button disabled={busy||!!failure} onClick={()=>load(rows[0].id)}>Ранее</button>}
        {!rows.length&&person&&<div className="empty">
          <Camera size={36} strokeWidth={1.5}/>
          <h1>Привет, я {person.name}!</h1>
          <p>Я {person.job.toLowerCase()} из Барселоны. {demo?'Спроси, как прошла съёмка на площади.':'О чём поболтаем?'}</p>
        </div>}
        {rows.map(m=><article key={m.id} className={m.author}>
          {m.text}
          <small>{m.author==='user'?'Вы':person?.name} · {new Date(m.created_at).toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit'})}</small>
          {m.error&&<div role="alert">{m.error} <button disabled={busy||pending||!!failure} onClick={()=>send(m)}>Повторить</button></div>}
        </article>)}
        {(busy||pending)&&<p role="status">{person?.name} печатает…</p>}
      </div>
      <footer>
        {failure&&<div role="alert">{failure.message} <button onClick={()=>failure.retry?send(failure.retry):load()}>Повторить</button></div>}
        {demo&&<><small>Демо отвечает только на эти реплики</small>
          <div className="chips">{person?.suggestions.map(q=><button key={q} disabled={busy||pending||!!failure}
            onClick={()=>{setDraft(q);input.current?.focus()}}>{q}</button>)}</div></>}
        <div className="composer">
          <textarea ref={input} rows={2} placeholder="Сообщение…" aria-label="Сообщение" value={draft}
            onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{
              if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();submit()}
            }}/>
          <button aria-label="Отправить" disabled={!draft.trim()||tooLong||busy||pending||!person||!!failure} onClick={()=>submit()}><ArrowUp/></button>
        </div>
        {tooLong&&<small>Максимум 4000 символов</small>}
      </footer>
    </section>
    {person&&<aside className={open?'show':''}>
      <div className="landscape"><button className="mobile" aria-label="Закрыть" onClick={()=>setOpen(false)}><X/></button></div>
      {avatar}
      <h2>{person.name}, {person.age}</h2>
      <span>{person.job} · AI-персонаж</span>
      <p><MapPin size={16}/> {person.city}, {person.country}</p>
      <hr/><p>{person.bio}</p>
    </aside>}
  </main>
}
createRoot(document.getElementById('root')!).render(<App/>)
