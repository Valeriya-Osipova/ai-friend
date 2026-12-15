import {useEffect,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {Info,X} from 'lucide-react'

type Snapshot={
  sections:Record<string,string[]>
  changes:string[]
  news:{url:string,source:string,title:string,archive:boolean,stale:boolean}[]
}

function Panel({url,close}:{url:string,close:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [data,setData]=useState<Snapshot|null>()
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    const controller=new AbortController()
    const node=dialog.current!
    node.showModal()
    fetch(url,{signal:controller.signal,cache:'no-store'}).then(response=>{
      if(!response.ok)throw Error()
      return response.json()
    }).then(setData).catch(()=>{if(!controller.signal.aborted)setFailed(true)})
    return ()=>{controller.abort();node.close()}
  },[url])
  return createPortal(<dialog className="explanation" aria-labelledby="why-title" ref={dialog}
    onCancel={close} onClick={e=>{if(e.target===dialog.current)close()}}>
    <div>
      <header><h2 id="why-title">Что повлияло на ответ?</h2>
        <button aria-label="Закрыть объяснение" onClick={close}><X size={20}/></button>
      </header>
      {failed?<p role="alert">Не удалось загрузить объяснение. Откройте его ещё раз.</p>:
       data===undefined?<p>Загрузка…</p>:data===null?<p>Для этого ответа контекст не сохранён.</p>:<>
        <p>Эти сведения были доступны при ответе. Какие из них сыграли роль, точно неизвестно.</p>
        {Object.entries(data.sections).map(([label,lines])=><section key={label}>
          <h3>{label}</h3>{lines.map((line,i)=><p key={i}>{line}</p>)}
        </section>)}
        {!!data.news.length&&<section><h3>Реальные новости</h3>
          {data.news.map(n=><p key={n.url}><a href={n.url} target="_blank" rel="noopener noreferrer">
            {n.source} · {n.title} ↗</a>{n.archive?' · Архив':n.stale?' · Из кэша':''}</p>)}
        </section>}
        {!!data.changes.length&&<section className="confirmed"><h3>Что изменилось после реплики</h3>
          {data.changes.map((line,i)=><p key={i}>{line}</p>)}</section>}
      </>}
    </div>
  </dialog>,document.body)
}

export function Explanation({url}:{url:string}){
  const [open,setOpen]=useState(false)
  return <>
    <button className="info" aria-label="Что повлияло на ответ?" aria-haspopup="dialog"
      title="Что повлияло на ответ?" onClick={()=>setOpen(true)}><Info size={16}/></button>
    {open&&<Panel url={url} close={()=>setOpen(false)}/>}
  </>
}
