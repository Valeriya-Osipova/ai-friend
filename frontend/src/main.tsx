import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowUp, ArrowLeft, Camera, ChevronDown, MapPin, X } from 'lucide-react'
import './style.css'
import { Memories } from './Memories'

import { api, type Character, type Send, type Message, type Conversation, type Social, type Provider } from './api'

const labels = {
  demo: 'Демо без нейросети',
  unchecked: 'OpenAI · нет проверки',
  connected: 'OpenAI · подключено',
  configuration_error: 'Ошибка настроек',
  connection_error: 'OpenAI · ошибка связи'
}

import { Life } from "./Life"
import { Communication, Rating, useAdaptation } from './Adaptation'

export type Emotion = {
  current_emotion:string, mood_label:string, immediate_reaction:string|null,
  reaction_label:string|null, reaction_duration_ms:number, reasons:string[]
}

function Mood({value}:{value:Emotion}){
  const emotion=value.immediate_reaction || value.current_emotion
  const icons:Record<string,string>={happy:'☀',excited:'✦',sad:'☂',neutral:'◯',tired:'☾',anxious:'≈',angry:'ϟ',embarrassed:'❀'}
  return <small className="mood" data-emotion={emotion} aria-live="polite">
    <span aria-hidden>{icons[emotion]}</span> {value.reaction_label || value.mood_label}
  </small>
}

function Avatar({person}:{person:{name:string,id:string}}){
  return <span aria-hidden className={'avatar '+person.id}>{person.name[0]}</span>
}

function App(){
  const [chats,setChats] = useState<Conversation[]>([])
  const [active,setActive] = useState(()=>localStorage.getItem('activeChat') || '')
  const [failed,setFailed] = useState(false)
  const version = useRef(0)
  async function refresh(){
    const current=++version.current
    try {
      const list=await api<Conversation[]>('characters')
      if(current!==version.current) return
      setChats(list)
      setFailed(false)
      setActive(id=>list.some(c=>c.id===id)?id:'')
    } catch { if(current===version.current) setFailed(true) }
  }
  useEffect(()=>{void refresh()},[])
  function select(id:string){
    localStorage.setItem('activeChat',id)
    setActive(id)
  }
  const selected=active || chats[0]?.id
  return <main className={active?'opened':'listing'}>
    <nav aria-label="Диалоги">
      <h2>Диалоги</h2>
      {failed&&<button onClick={refresh}>Обновить список</button>}
      {chats.map(c=><button key={c.id} aria-current={selected===c.id} onClick={()=>select(c.id)}>
        <Avatar person={c}/>
        <span className="preview"><b>{c.name}</b>{c.social.unread>0&&<em className="unread" aria-label="Непрочитанные">{c.social.unread}</em>}
          <small>{c.last?(c.last.author==='user'?'Вы · ':'')+c.last.text:'Начать разговор'}</small>
        </span>
        {c.last&&<time>{new Date(c.last.created_at).toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit'})}</time>}
      </button>)}
    </nav>
    {chats.map(c=><Chat social={c.social} latest={c.last?.id} key={c.id} id={c.id} visible={selected===c.id}
      back={()=>select('')} refresh={refresh}/>)}
  </main>
}

type ChatProps={social:Social,latest?:number,id:string,visible:boolean,back:()=>void,refresh:()=>Promise<void>}

function Chat({id,social,latest,visible,back,refresh}:ChatProps){
  const path='characters/'+id
  const [emotion,setEmotion]=useState<Emotion>()
  const active=useRef(visible)
  active.current=visible
  useEffect(()=>{
    if(!emotion?.immediate_reaction)return
    const reset=()=>setEmotion({...emotion,immediate_reaction:null,reaction_label:null})
    if(!visible){reset(); return}
    const timer=setTimeout(reset,emotion.reaction_duration_ms)
    return ()=>clearTimeout(timer)
  },[emotion,visible])
  const draftKey='draft:'+id
  const [loading,setLoading]=useState(false)
  const [expanded,setExpanded]=useState(false)
  const [person,setPerson] = useState<Character>()
  const [rows,setRows] = useState<Message[]>([])
  const [draft,setDraft] = useState(()=>sessionStorage.getItem(draftKey)||'')
  useEffect(()=>sessionStorage.setItem(draftKey,draft),[draft])
  const [busy,setBusy] = useState(false)
  const [failure,setFailure] = useState<{message:string, retry?:Send}>()
  const [more,setMore] = useState(false)
  const [open,setOpen] = useState(false)
  const feed = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const pending = rows.some(m=>m.status==='pending')
  const settings=useAdaptation(path,rows.at(-1)?.id??0)
  const [notice,setNotice]=useState('')
  const lastPing=useRef(0)
  const typing=useRef(0)
  const checking=useRef(false)
  const blocked=useRef(false)
  blocked.current=busy||pending||loading||!!failure
  async function check(){
    if(document.hidden||checking.current||blocked.current||Date.now()-typing.current<social.typing*1000)return
    checking.current=true
    try{
      if(social.enabled)await api<number|null>(path+'/initiative',{})
      await refresh()
    }catch{setNotice('Не удалось проверить самостоятельные сообщения')}
    finally{checking.current=false}
  }
  useEffect(()=>{
    const tick=()=>void check()
    const timer=setInterval(tick,social.poll*1000)
    const start=setTimeout(tick,500)
    document.addEventListener('visibilitychange',tick)
    return ()=>{
      clearInterval(timer)
      clearTimeout(start)
      document.removeEventListener('visibilitychange',tick)
    }
  },[social.enabled,social.poll,social.typing])
  useEffect(()=>{
    if(!latest||loading||busy||pending||failure||latest<=(rows.at(-1)?.id??0))return
    void api<Message[]>(path+'/messages').then(page=>{
      setRows(prev=>[...prev,...page.filter(item=>item.id>(prev.at(-1)?.id??0))])
      if(active.current)bottom()
    }).catch(()=>setNotice('Обновите чат'))
  },[latest,loading,busy,pending])
  useEffect(()=>{
    const last=rows.at(-1)?.id
    if(!visible||!social.unread||!last||open)return
    const mark=()=>{
      if(!document.hidden&&feed.current?.offsetWidth)
        void fetch('/api/'+path+'/read/'+last,{method:'PUT'}).then(r=>{if(r.ok)void refresh()})
    }
    mark()
    document.addEventListener('visibilitychange',mark)
    return ()=>document.removeEventListener('visibilitychange',mark)
  },[visible,social.unread,rows,open])
  async function toggle(){
    const enabled=!social.enabled
    if(enabled&&social.paid&&!confirm('Каждое самостоятельное сообщение расходует средства OpenAI API. Включить для этого персонажа?'))return
    try{
      const response=await fetch('/api/'+path+'/initiative',{method:'PUT',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled,paid:social.paid})})
      if(!response.ok)throw Error()
      setNotice('')
      await refresh()
    }catch{setNotice('Не удалось изменить настройку')}
  }
  function typeText(text:string){
    setDraft(text)
    if(social.enabled&&Date.now()-lastPing.current>social.typing*250){
      lastPing.current=Date.now()
      void fetch('/api/'+path+'/typing',{method:'PUT'})
    }
    typing.current=Date.now()
  }
  const providerVersion = useRef(0)
  const [provider,setProvider] = useState<Provider>()
  const demo = !!person?.suggestions.length && provider?.state === 'demo'
  async function refreshProvider(){
    const version=++providerVersion.current
    try {
      const result=await api<Provider>('provider')
      if(providerVersion.current===version) setProvider(result)
    } catch { if(providerVersion.current===version) setProvider(undefined) }
  }
  const bottom = ()=>requestAnimationFrame(()=>{
    if(feed.current) feed.current.scrollTop=feed.current.scrollHeight
  })

  async function load(before?:number){
    setLoading(true)
    try {
      const [profile,page] = await Promise.all([
        api<Character>(path),api<Message[]>(path+'/messages'+(before?'?before='+before:''))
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
      if(pending){void refresh(); void refreshProvider()}
    } catch { setFailure({message:'Не удалось загрузить чат. Проверьте соединение.'}) }
    finally {setLoading(false)}
  }
  useEffect(()=>{void load()},[])
  useEffect(()=>{
    if(visible){bottom(); void refreshProvider()}
    else setOpen(false)
  },[visible])
  useEffect(()=>{
    if(pending&&!busy){
      const timer=setTimeout(()=>void load(),1500)
      return ()=>clearTimeout(timer)
    }
  },[rows,busy])

  async function send(item:Send){
    if(busy||loading||pending||!person||!item.text) return
    const {text,client_message_id,news_id}=item
    typing.current=0
    setBusy(true)
    setFailure(undefined)
    setRows(prev=>prev.some(m=>m.client_message_id===client_message_id)?
      prev.map(m=>m.client_message_id===client_message_id?{...m,status:'pending',error:null}:m):
      [...prev,{text,client_message_id,id:-1,status:'pending',author:'user',created_at:new Date().toISOString(),error:null}])
    bottom()
    try {
      const {messages:pair,emotions}=await api<{messages:Message[],emotions:Emotion}>(path+'/messages?emotions=true',{text,client_message_id,news_id})
      setEmotion(active.current?emotions:{...emotions,immediate_reaction:null,reaction_label:null})
      setRows(prev=>[...prev.filter(m=>m.client_message_id!==client_message_id),...pair].sort((a,b)=>a.id-b.id))
    } catch(e){
      setRows(prev=>prev.map(m=>m.client_message_id===client_message_id?{...m,status:'failed'}:m))
      setFailure({message:e instanceof Error && !(e instanceof TypeError)?e.message:'Связь прервалась.', retry:item})
    } finally {void refresh(); void refreshProvider(); setBusy(false); bottom(); input.current?.focus()}
  }
  function submit(text=draft){
    if(!text.trim()||busy||loading||pending||!person||failure||Array.from(text).length>4000) return
    setDraft('')
    void send({text:text.trim(),client_message_id:crypto.randomUUID()})
  }
  const avatar=person&&<Avatar person={person}/>
  const identity=<>{avatar}<span><b>{person?.name||'…'}</b>{emotion&&<Mood value={emotion}/>}</span></>
  const tooLong=Array.from(draft).length>4000
  return <div className={visible?"conversation":"hidden"} onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}>
    <section>
      <header>
        <button className="mobile back" aria-label="К диалогам" onClick={()=>{setOpen(false);back()}}><ArrowLeft size={20}/></button>
        <div className="desktop">{identity}</div>
        <button className="mobile" onClick={()=>setOpen(!open)} aria-expanded={open}>{identity}<ChevronDown size={16}/></button>
        {person&&<span className="mode" title={provider?.detail}>{provider?labels[provider.state]:'Нет данных'}</span>}
      </header>
      <div className="feed" ref={feed} role="log">
        {more&&<button disabled={busy||loading||!!failure} onClick={()=>load(rows[0].id)}>Ранее</button>}
        {!rows.length&&person&&<div className="empty">
          <Camera size={36} strokeWidth={1.5}/>
          <h1>Привет, я {person.name}!</h1>
          <p>{person.job} · {person.city}<br/>{demo?'Выбери реплику ниже, чтобы начать.':'О чём поболтаем?'}</p>
        </div>}
        {rows.map(m=>{
          const parts=m.author==='assistant' && m.parts?.length ? m.parts : [m.text]
          return parts.map((part,index)=><article key={m.id+':'+index} className={m.author}>
          {part}
          {m.news&&index===parts.length-1&&<div className="news">
            <strong>Реальная новость{m.news.archive?' · Архив':m.news.stale?' · Из кэша':''}</strong>
            <div>{m.news.title}</div>
            <small>{m.news.source} · {new Date(m.news.published).toLocaleDateString('ru')}</small>
            {m.news.stale&&<small>Получено {new Date(m.news.fetched).toLocaleString('ru')}</small>}
            <a href={m.news.url} target="_blank" rel="noopener noreferrer">Открыть источник ↗</a>
            <button disabled={busy||loading||pending||!!failure} onClick={()=>send({
              text:'Что ты думаешь об этой публикации?',news_id:m.news!.id,client_message_id:crypto.randomUUID()
            })}>Обсудить</button>
          </div>}
          <small>{m.author==='user'?'Вы':person?.name} · {new Date(m.created_at).toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit'})}</small>
          {m.author==='assistant'&&index===parts.length-1&&<Rating settings={settings} id={m.id} disabled={busy||pending}/>}
          {m.error&&<div role="alert">{m.error} <button disabled={busy||loading||pending||!!failure} onClick={()=>send(m)}>Повторить</button></div>}
        </article>)
        })}
        {loading&&<p>Загрузка…</p>}
        {(busy||pending)&&<p role="status">{person?.name} печатает…</p>}
      </div>
      <footer>
        {failure&&<div role="alert">{failure.message} <button onClick={()=>failure.retry?send(failure.retry):load()}>Повторить</button></div>}
        {demo&&<><small>Демо · готовые реплики и память. Например, «Мою собаку зовут Луна», «Как зовут мою собаку?»</small>
          <div className={expanded?"chips expanded":"chips"}>{person?.suggestions.slice(0,expanded?undefined:3).map(q=><button key={q} disabled={busy||loading||pending||!!failure}
            onClick={()=>{setDraft(q);input.current?.focus()}}>{q}</button>)}
            <button aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}>{expanded?'Свернуть':'Все реплики'}</button>
          </div></>}
        <div className="composer">
          <textarea ref={input} rows={2} placeholder="Сообщение…" aria-label="Сообщение" value={draft}
            onChange={e=>typeText(e.target.value)} onKeyDown={e=>{
              if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();submit()}
            }}/>
          <button aria-label="Отправить" disabled={!draft.trim()||tooLong||busy||loading||pending||!person||!!failure} onClick={()=>submit()}><ArrowUp/></button>
        </div>
        {tooLong&&<small>Максимум 4000 символов</small>}
      </footer>
    </section>
    {person&&<aside className={open?'show':''}>
      <div className="landscape"><button className="mobile" aria-label="Закрыть" onClick={()=>setOpen(false)}><X/></button></div>
      {avatar}
      <h2>{person.name} {person.surname}, {person.age}</h2>
      <span>{person.job} · AI-персонаж</span>
      <p><MapPin size={16}/> {person.city}, {person.country}</p>
      {emotion&&<div className="mood-details">
        <Mood value={{...emotion,immediate_reaction:null,reaction_label:null}}/>
        <h3>Что повлияло на настроение</h3>
        {emotion.reasons.length?emotion.reasons.map((reason,i)=><p key={i}>{reason}</p>):<p>Пока без изменений</p>}
      </div>}
      <Communication settings={settings} disabled={busy||pending}/>
      <div className="social">
        <strong>Отношения · {social.label}</strong>
        <label><input type="checkbox" checked={social.enabled} onChange={toggle}/> Может писать самостоятельно</label>
        <small>Иногда начинает разговор, пока приложение открыто.{social.paid?' Расходует средства OpenAI API.':''}</small>
        {notice&&<p role="alert">{notice}</p>}
      </div>
      <Life onAdvance={()=>void check()} path={path} visible={visible} busy={busy||pending} onMood={next=>setEmotion(prev=>
        prev?.immediate_reaction && prev.reasons.join()===next.reasons.join()?prev:next)}/>
      <Memories id={id} revision={rows.at(-1)?.id??0}/>
      <hr/><div className="about"><p>{person.bio}</p>
        <h3>Интересы</h3><p>{person.interests.join(' · ')}</p>
        <h3>Характер</h3><p>{person.traits.join(' · ')}</p></div>
    </aside>}
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
