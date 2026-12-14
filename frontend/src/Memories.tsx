import { useEffect, useState } from 'react'
import { BookOpen, ChevronDown } from 'lucide-react'
import { api } from './api'
import './memories.css'

const categories = {
  personal:'Обо мне', career:'Работа и учёба', interest:'Интересы',
  preference:'Предпочтения', relationship:'Близкие и питомцы',
  event:'События', plan:'Планы', emotional_event:'Переживания',
  shared_memory:'Наши воспоминания', promise:'Обещания'
}
const subjects = {user:'Обо мне', shared:'О нас', character:'О персонаже', third_party:'О других'}
const labels:Record<string,string> = {
  dog:'Собака', cat:'Кошка', name:'Имя', age:'Возраст', birthday:'День рождения',
  city:'Город', job:'Профессия', interest:'Увлечение'
}
type Fact = {
  id:number, category:keyof typeof categories, subject:keyof typeof subjects,
  memory_key:string, entity_id:string, value:string, created_at:string,
  event_at:string|null, source_type:string, source_text?:string|null
}

async function mutate(path:string,value?:string){
  const res=await fetch('/api/'+path, value===undefined?{method:'DELETE'}:{
    method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify({value})
  })
  if(!res.ok){
    const detail=(await res.json().catch(()=>({}))).detail
    throw new Error(typeof detail==='string'?detail:'Проверьте значение и повторите.')
  }
}

function MemoryCard({fact,path,changed}:{fact:Fact,path:string,changed:(notice:string)=>void}){
  const [editing,setEditing]=useState(false)
  const [value,setValue]=useState(fact.value)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [source,setSource]=useState('')
  const url=path+'/'+fact.id

  async function act(action:'source'|'delete'|'edit'){
    if(action==='delete'&&!window.confirm('Удалить воспоминание? Переписка останется.')) return
    setBusy(true)
    setError('')
    try {
      if(action==='source'){
        setSource(source?'':(await api<Fact>(url)).source_text||'Исходное сообщение недоступно.')
      } else {
        await mutate(url,action==='edit'?value.trim():undefined)
        setEditing(false)
        changed(action==='edit'?'Изменения сохранены':'Воспоминание удалено')
      }
    } catch(e){setError(e instanceof Error && !(e instanceof TypeError)?e.message:'Не удалось выполнить действие.')}
    finally {setBusy(false)}
  }
  const who=fact.entity_id.startsWith('user.')?'Мой близкий · '+fact.entity_id.slice(5):
    fact.entity_id.startsWith('character.')?'Окружение персонажа':subjects[fact.subject]
  return <div className="fact">
    <small>{who} · {new Date(fact.created_at).toLocaleDateString('ru')}</small>
    <strong>{labels[fact.memory_key]||categories[fact.category]}</strong>
    {editing?<form onSubmit={e=>{e.preventDefault();void act('edit')}}>
      <textarea aria-label="Текст воспоминания" maxLength={300} value={value}
        onChange={e=>setValue(e.target.value)}/>
      <div className="actions">
        <button disabled={busy||!value.trim()}>Сохранить</button>
        <button type="button" disabled={busy} onClick={()=>setEditing(false)}>Отмена</button>
      </div>
    </form>:<>
      <div className="value">{fact.value}</div>
      {fact.event_at&&<small>Дата события · {fact.event_at}</small>}
      {fact.source_type==='manual'&&<small>Исправлено вручную</small>}
      <div className="actions">
        <button disabled={busy} onClick={()=>act('source')}>{source?'Скрыть':'Источник'}</button>
        <button disabled={busy} onClick={()=>{setValue(fact.value);setEditing(true)}}>Изменить</button>
        <button disabled={busy} className="remove" onClick={()=>act('delete')}>Удалить</button>
      </div>
    </>}
    {source&&<blockquote>{source}</blockquote>}
    {error&&<small role="alert">{error}</small>}
  </div>
}

export function Memories({id,revision}:{id:string,revision:number}){
  const [open,setOpen]=useState(false)
  const [q,setQ]=useState('')
  const [category,setCategory]=useState('')
  const [offset,setOffset]=useState(0)
  const [rows,setRows]=useState<Fact[]>([])
  const [loading,setLoading]=useState(false)
  const [error,setError]=useState(false)
  const [notice,setNotice]=useState('')
  const [version,setVersion]=useState(0)
  const path='characters/'+id+'/memories'
  const size=5

  function reload(msg:string){
    setNotice(msg)
    setOffset(0)
    setVersion(n=>n+1)
  }
  useEffect(()=>{
    if(!open)return
    let live=true
    setLoading(true)
    setError(false)
    const params=new URLSearchParams({q,limit:String(size+1),offset:String(offset)})
    if(category)params.set('category',category)
    const timer=setTimeout(()=>{
      api<Fact[]>(path+'?'+params).then(data=>{if(live)setRows(data)})
        .catch(()=>{if(live)setError(true)}).finally(()=>{if(live)setLoading(false)})
    },120)
    return ()=>{live=false;clearTimeout(timer)}
  },[open,path,revision,q,category,version,offset])

  async function clear(){
    if(!window.confirm('Очистить всю память этого персонажа, включая скрытые фильтром записи? Переписка останется.')) return
    try {await mutate(path);setQ('');setCategory('');reload('Память очищена')}
    catch {setNotice('Не удалось очистить память. Повторите после ответа.')}
  }

  return <div className="memories">
    <button className="open-memory" aria-expanded={open} onClick={()=>{setOpen(!open);setNotice('')}}>
      <BookOpen size={18}/>Воспоминания<ChevronDown size={16}/>
    </button>
    {open&&<>
      <small>Удаление из памяти сохраняет сообщения в чате. После правок прежние реплики не отправляются модели.</small>
      <input type="search" aria-label="Поиск воспоминаний" placeholder="Поиск" value={q} maxLength={100}
        onChange={e=>{setQ(e.target.value);reload('')}}/>
      <select aria-label="Категория" value={category} onChange={e=>{setCategory(e.target.value);reload('')}}>
        <option value="">Все категории</option>
        {Object.entries(categories).map(([k,v])=><option key={k} value={k}>{v}</option>)}
      </select>
      {notice&&<p role="status">{notice}</p>}
      {loading?<p>Загрузка…</p>:error?<div role="alert">Ошибка загрузки <button onClick={()=>reload('')}>Повторить</button></div>:<>
        {!rows.length&&<p>{q||category?'Ничего не найдено':'Воспоминаний пока нет'}</p>}
        {rows.slice(0,size).map(f=><MemoryCard key={f.id} fact={f} path={path} changed={reload}/>)}
        <div className="actions">
          {offset>0&&<button onClick={()=>setOffset(offset-size)}>Назад</button>}
          {rows.length>size&&<button onClick={()=>setOffset(offset+size)}>Далее</button>}
        </div>
        {(rows.length>0||q||category)&&<button className="remove" onClick={clear}>Очистить всю память</button>}
      </>}
    </>}
  </div>
}
