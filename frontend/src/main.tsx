import { Fragment, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { SendHorizontal, Ellipsis, Sparkles, MapPin, X, Settings, Clock3, Users, Smile, Guitar, Camera, Paperclip } from 'lucide-react'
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

import {useDelivery} from './useDelivery'
import {Scene} from './Scene'
import { useLife } from "./Life"
import { Communication, Rating, useAdaptation } from './Adaptation'

export type Emotion = {
  current_emotion:string, mood_label:string, immediate_reaction:string|null,
  reaction_label:string|null, reasons:string[]
}

function Mood({value}:{value:Emotion}){
  const emotion=value.immediate_reaction || value.current_emotion
  return <small className="mood" data-emotion={emotion} aria-live="polite">
    <Smile size={17}/> {value.reaction_label || value.mood_label}
  </small>
}

function Avatar({person}:{person:{name:string,id:string}}){
  return <img alt="" className={'avatar '+person.id} src={'/characters/'+person.id+'/avatar.png'}/>
}

function dateLabel(date:string){
  const local=(d:Date)=>d.toLocaleDateString('ru')
  const yesterday=new Date()
  yesterday.setDate(yesterday.getDate()-1)
  const day=local(new Date(date))
  return day===local(new Date())?'Сегодня':day===local(yesterday)?'Вчера':day
}

function App(){
  const [preferences,showPreferences]=useState(0)
  useEffect(()=>{
    const viewport=window.visualViewport
    const resize=()=>{
      const height=viewport?.height??innerHeight
      document.documentElement.style.setProperty('--viewport',height+'px')
      document.documentElement.classList.toggle('keyboard',innerHeight-height>120)
    }
    resize()
    viewport?.addEventListener('resize',resize)
    return ()=>viewport?.removeEventListener('resize',resize)
  },[])
  const [previews,setPreviews]=useState<Record<string,Message|undefined>>({})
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
      <div className="brand"><svg viewBox="0 0 32 32" width="32" aria-hidden="true"><path fill="currentColor" fillRule="evenodd" d="M16 1 Q19 13 31 16 Q19 19 16 31 Q13 19 1 16 Q13 13 16 1 M16 12 L20 16 16 20 12 16Z"/></svg>Рядом</div>
      {failed&&<button onClick={refresh}>Обновить список</button>}
      {chats.map(c=><button key={c.id} aria-label={c.name+(c.social.unread?', непрочитанных '+c.social.unread:'')} aria-current={selected===c.id} onClick={()=>select(c.id)}>
        <Avatar person={c}/>
        <span className="preview"><b>{c.name}</b>{c.social.unread>0&&<em className="unread" aria-label="Непрочитанные">{c.social.unread}</em>}
          <small>{previews[c.id]?(previews[c.id]?.author==='user'?'Вы · ':'')+previews[c.id]?.text:'Начать разговор'}</small>
        </span>
        {c.last&&<time>{new Date(c.last.created_at).toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit'})}</time>}
      </button>)}
      <button className="gear" title="Настройки общения" aria-label="Настройки общения" disabled={!selected} onClick={()=>showPreferences(n=>n+1)}><Settings/></button>
    </nav>
    {chats.map(c=><Chat social={c.social} latest={c.last?.id} key={c.id} id={c.id} visible={selected===c.id}
      preferences={preferences} refresh={refresh} preview={last=>setPreviews(prev=>({...prev,[c.id]:last}))}/>)}
  </main>
}

type ChatProps={preview:(last:Message)=>void,social:Social,latest?:number,id:string,visible:boolean,preferences:number,refresh:()=>Promise<void>}

function Chat({preview,id,social,latest,visible,preferences,refresh}:ChatProps){
  const path='characters/'+id
  const [emotion,setEmotion]=useState<Emotion>()
  function syncEmotion(next:Emotion,advanced=false){
    // До 011 /life не знает о реакции из ответа на сообщение.
    setEmotion(prev=>!advanced && 'reaction_duration_ms' in next &&
      !next.immediate_reaction && prev?.immediate_reaction
      ? {...next,immediate_reaction:prev.immediate_reaction,reaction_label:prev.reaction_label}
      : next)
  }
  const active=useRef(visible)
  active.current=visible
  const delivery=useDelivery(visible)
  const incoming=useRef(new Map<number,number>())
  const requestVersion=useRef(0)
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
  useEffect(()=>{
    const last=rows.at(-1)
    if(last&&!delivery.progress)preview(last)
  },[rows,delivery.progress])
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
      if(social.enabled){
        const started=performance.now()
        const turn=active.current?delivery.begin(started):undefined
        try{
          const id=await api<number|null>(path+'/initiative',{})
          if(id&&active.current)incoming.current.set(id,started)
        }finally{
          if(turn)delivery.cancel(turn)
        }
      }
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
    const version=++requestVersion.current
    void api<Message[]>(path+'/messages').then(async page=>{
      if(version!==requestVersion.current||blocked.current)return
      const fresh=page.filter(item=>item.id>(rows.at(-1)?.id??0))
      if(!fresh.length)return
      blocked.current=true
      setBusy(true)
      try{
        for(const item of fresh){
          const append=()=>setRows(prev=>prev.some(m=>m.id===item.id)?prev:[...prev,item])
          const initiative=item.author==='assistant'&&!page.some(m=>
            m.author==='user'&&m.client_message_id===item.client_message_id)
          if(initiative&&active.current){
            await delivery.show(delivery.begin(incoming.current.get(item.id)),item,append)
          }else append()
          incoming.current.delete(item.id)
        }
      }finally{setBusy(false);bottom()}
    }).catch(()=>setNotice('Обновите чат'))
  },[latest,loading,busy,pending,failure])
  useEffect(()=>{
    const last=rows.at(-1)?.id
    if(!visible||!social.unread||!last||open||busy||pending)return
    const mark=()=>{
      if(!document.hidden&&feed.current?.offsetWidth)
        void fetch('/api/'+path+'/read/'+last,{method:'PUT'}).then(r=>{if(r.ok)void refresh()})
    }
    mark()
    document.addEventListener('visibilitychange',mark)
    return ()=>document.removeEventListener('visibilitychange',mark)
  },[visible,social.unread,rows,open,busy,pending])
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

  useEffect(()=>{
    if(visible&&(delivery.typing||delivery.progress))bottom()
  },[delivery.typing,delivery.progress,visible])
  async function load(before?:number){
    requestVersion.current++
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
    requestVersion.current++
    const turn=delivery.begin()
    typing.current=0
    setBusy(true)
    setFailure(undefined)
    setRows(prev=>prev.some(m=>m.client_message_id===client_message_id)?
      prev.map(m=>m.client_message_id===client_message_id?{...m,status:'pending',error:null}:m):
      [...prev,{text,client_message_id,id:-1,status:'pending',author:'user',created_at:new Date().toISOString(),error:null}])
    bottom()
    try {
      const {messages:pair,emotions}=await api<{messages:Message[],emotions:Emotion}>(path+'/messages?emotions=true',{text,client_message_id,news_id})
      await delivery.show(turn,pair[1],()=>{
        syncEmotion(emotions)
        setRows(prev=>[...prev.filter(m=>m.client_message_id!==client_message_id),...pair].sort((a,b)=>a.id-b.id))
      })
    } catch(e){
      delivery.clear()
      setRows(prev=>prev.map(m=>m.client_message_id===client_message_id?{...m,status:'failed'}:m))
      setFailure({message:e instanceof Error && !(e instanceof TypeError)?e.message:'Связь прервалась.', retry:item})
    } finally {void refresh(); void refreshProvider(); setBusy(false); bottom(); if(active.current)input.current?.focus()}
  }
  function submit(text=draft){
    if(!text.trim()||busy||loading||pending||!person||failure||Array.from(text).length>4000) return
    setDraft('')
    void send({text:text.trim(),client_message_id:crypto.randomUUID()})
  }
  // При перезагрузке сначала проверяем историю на незавершённый ответ.
  const life=useLife({path,visible,busy:!person||busy||pending,onAdvance:()=>void check(),onMood:syncEmotion})
  const profile=useRef<HTMLElement>(null)
  const menu=useRef<HTMLButtonElement>(null)
  const clock=useRef<HTMLDetailsElement>(null)
  useEffect(()=>{
    if(visible&&preferences){
      setOpen(true)
      requestAnimationFrame(()=>{
        const panel=profile.current?.querySelector('details')
        if(panel){panel.open=true;panel.querySelector('summary')?.focus()}
      })
    }
  },[preferences])
  useEffect(()=>{
    if(open)profile.current?.querySelector('button')?.focus()
    if(!visible){setExpanded(false);clock.current?.removeAttribute('open')}
  },[open,visible])
  function closeProfile(){setOpen(false);menu.current?.focus()}
  const avatar=person&&<Avatar person={person}/>
  const tooLong=Array.from(draft).length>4000
  return <div className={visible?"conversation":"hidden"} onKeyDown={e=>{if(e.key==='Escape'){if(open)closeProfile();setExpanded(false);clock.current?.removeAttribute('open')}}}>
    <div className="scene" onClick={e=>{if(!clock.current?.contains(e.target as Node))clock.current?.removeAttribute('open')}}>
      {visible&&<Scene id={id} emotion={emotion}/>}
      {person&&<>
        <div className="intro"><h1>{person.name} {person.surname}</h1><span><Sparkles size={14}/> AI-персонаж</span></div>
        <div className="facts">
          <details ref={clock} className="clock">
            <summary title="Игровое время и перемотка"><MapPin size={18}/>{person.city} · {life.data?.local.slice(11,16)??'…'}<Clock3 size={20}/></summary>
            <div className="steps">Игровое время {life.data?.local.slice(0,10).split('-').reverse().join('.')}{life.controls}</div>
          </details>
          {emotion&&<Mood value={emotion}/>}
          {life.data&&<span>{id==='mark'?<Guitar size={17}/>:<Camera size={17}/>}<span className="activity">{life.data.activity}</span></span>}
          <span><Users size={18}/>{social.label}</span>
        </div>
      </>}
    </div>
    <section>
      <header inert={open}>
        {avatar}<h2>Переписка</h2>
        <button ref={menu} className="menu" aria-label="Профиль" aria-expanded={open} onClick={()=>setOpen(true)} disabled={!person}><Ellipsis size={29}/></button>
      </header>
      <div className="feed" aria-busy={busy||pending} inert={open} ref={feed} role="log">
        {more&&<button disabled={busy||loading||!!failure} onClick={()=>load(rows[0].id)}>Ранее</button>}
        {!rows.length&&person&&<div className="empty">
          <Camera size={36} strokeWidth={1.5}/>
          <h1>Привет, я {person.name}!</h1>
          <p>{person.job} · {person.city}<br/>{demo?'Выбери реплику ниже, чтобы начать.':'О чём поболтаем?'}</p>
        </div>}
        {rows.map((m,i)=>{
          const parts=m.author==='assistant' && m.parts?.length ? m.parts : [m.text]
          return <Fragment key={m.id}>
          {(!i||dateLabel(rows[i-1].created_at)!==dateLabel(m.created_at))&&<div className="day">{dateLabel(m.created_at)}</div>}
          {parts.slice(0,delivery.progress?.id===m.id?delivery.progress.count:parts.length).map((part,index)=><div className={'line '+m.author} key={index}>
          {m.author==='assistant'&&avatar}
          <article className={m.author} title={new Date(m.created_at).toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit'})}>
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
          {m.author==='assistant'&&index===parts.length-1&&<Rating settings={settings} id={m.id} disabled={busy||pending}/>}
          {m.error&&<div role="alert">{m.error} <button disabled={busy||loading||pending||!!failure} onClick={()=>send(m)}>Повторить</button></div>}
        </article></div>)}
        </Fragment>
        })}
        {loading&&<p>Загрузка…</p>}
        {(delivery.typing||(!busy&&pending))&&<p role="status" className="typing">{person?.name} печатает<span>.</span><span>.</span><span>.</span></p>}
      </div>
      <footer inert={open}>
        {emotion&&"reaction_duration_ms" in emotion&&<small>Перезапустите API для сохранения реакций по игровому времени.</small>}
        {failure&&<div role="alert">{failure.message} <button onClick={()=>failure.retry?send(failure.retry):load()}>Повторить</button></div>}
        {demo&&expanded&&<div className="chips">{person?.suggestions.map(q=><button key={q} disabled={busy||loading||pending||!!failure}
          onClick={()=>{setDraft(q);setExpanded(false);input.current?.focus()}}>{q}</button>)}</div>}
        <div className="composer">
          {demo&&<button aria-label="Готовые реплики" aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}><Paperclip/></button>}
          <textarea ref={input} rows={1} placeholder="Написать сообщение…" aria-label="Сообщение" value={draft}
            onChange={e=>typeText(e.target.value)} onKeyDown={e=>{
              if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();submit()}
            }}/>
          <button aria-label="Отправить" disabled={!draft.trim()||tooLong||busy||loading||pending||!person||!!failure} onClick={()=>submit()}><SendHorizontal fill="currentColor"/></button>
        </div>
        {tooLong&&<small>Максимум 4000 символов</small>}
      </footer>
    {person&&<aside ref={profile} className={open?'show':''} aria-label="Профиль персонажа">
      <button className="close" aria-label="Закрыть" onClick={closeProfile}><X/></button>
      {avatar}
      <h2>{person.name} {person.surname}, {person.age}</h2>
      <span>{person.job} · AI-персонаж</span>
      <div className="mode" title={provider?.detail}>{provider?labels[provider.state]:'Нет данных'}</div>
      <p><MapPin size={16}/> {person.city}, {person.country}</p>
      {emotion&&<div className="mood-details">
        <Mood value={emotion}/>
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
      {life.panel}
      <Memories id={id} revision={rows.at(-1)?.id??0}/>
      <hr/><div className="about"><p>{person.bio}</p>
        <h3>Интересы</h3><p>{person.interests.join(' · ')}</p>
        <h3>Характер</h3><p>{person.traits.join(' · ')}</p></div>
    </aside>}
    </section>
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
