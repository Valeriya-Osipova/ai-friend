import {useEffect, useRef, useState} from 'react'
import {api} from './api'
import type {Emotion} from './main'

type Step={hours:number,request_id:string}
type Snapshot={
  zone:string,local:string,activity:string,complete:boolean,emotions:Emotion,
  events:{event_id:string,game_at:string,description:string}[]
}

export function useLife({path,visible,busy,onMood,onAdvance}:{
  onAdvance:()=>void,path:string,visible:boolean,busy:boolean,onMood:(value:Emotion,advanced:boolean)=>void
}){
  const [data,setData]=useState<Snapshot>()
  const [error,setError]=useState(false)
  const [saving,setSaving]=useState(false)
  const retry=useRef<Step|undefined>(undefined)
  const version=useRef(0)
  async function update(step?:Step){
    const request=++version.current
    if(step)setSaving(true)
    try{
      const next=await api<Snapshot>(path+(step?'/advance':'/life'),step)
      if(request!==version.current)return
      setData(next)
      onMood(next.emotions,!!step)
      if(step)onAdvance()
      retry.current=undefined
      setError(false)
    }catch{
      if(request===version.current){
        retry.current=step
        setError(true)
      }
    }finally{if(step)setSaving(false)}
  }
  useEffect(()=>{
    if(busy&&!saving)version.current++
    if(!visible||busy||saving||error)return
    void update()
    const id=setInterval(()=>void update(),30000)
    return ()=>clearInterval(id)
  },[visible,busy,error,saving,path])
  const controls = error?<button disabled={busy||saving} onClick={()=>update(retry.current)}>Повторить обновление</button>:
      <div>{[1,24,168].map((hours,i)=><button key={hours} disabled={busy||saving||!data}
        onClick={()=>update({hours,request_id:crypto.randomUUID()})}>{['+1 час','+1 день','+7 дней'][i]}</button>)}</div>
  const panel = <div className="life">
    {data&&<><strong>Игровое время · {data.local.slice(11,16)}</strong>
      <p>{data.local.slice(0,10).split('-').reverse().join('.')} · Сейчас {data.activity}</p></>}
    {controls}
    <details>
      <summary>События жизни</summary>
      <small>Вымышленная история{data?.complete?' · завершена':''}</small>
      {data&&!data.events.length&&<p>Пока нет событий</p>}
      {data?.events.slice().reverse().map(event=><p key={event.event_id}>
        <strong>{new Date(event.game_at).toLocaleDateString('ru',{timeZone:data.zone})}</strong> {event.description}
      </p>)}
    </details>
  </div>
  return {data,controls,panel}
}
