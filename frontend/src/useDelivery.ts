import {useEffect, useRef, useState} from 'react'
import type {Message} from './api'

function delay(text:string,first:boolean){
  const length=Array.from(text).length
  return Math.min(2000,Math.max(first?800:700,(first?500:450)+length*20))
}

// Один экземпляр на чат. При уходе из него показываем сохранённый ответ целиком.
export function useDelivery(visible:boolean){
  const [typing,setTyping]=useState(false)
  const [progress,setProgress]=useState<{id:number,count:number}>()
  const generation=useRef(0)
  const indicator=useRef<number|undefined>(undefined)
  const wake=useRef<(()=>void)|undefined>(undefined)
  const current=useRef(visible)
  current.current=visible

  function clear(){
    generation.current++
    window.clearTimeout(indicator.current)
    wake.current?.()
    setProgress(undefined)
    setTyping(false)
  }
  useEffect(()=>()=>clear(),[visible])

  function begin(started=performance.now()){
    clear()
    const token=generation.current
    if(current.current){
      indicator.current=window.setTimeout(()=>setTyping(true),Math.max(0,250-(performance.now()-started)))
    }
    return {token,started}
  }

  async function show(turn:ReturnType<typeof begin>,message:Message,reveal:()=>void){
    const parts=message.parts?.length?message.parts:[message.text]
    const active=()=>current.current&&generation.current===turn.token
    for(let i=0;i<parts.length;i++){
      const remaining=delay(parts[i],i===0)-(i===0?performance.now()-turn.started:0)
      if(active()&&remaining>0){
        if(i>0){
          setTyping(false)
          indicator.current=window.setTimeout(()=>setTyping(true),100)
        }
        await new Promise<void>(resolve=>{
          const timer=window.setTimeout(resolve,remaining)
          wake.current=()=>{window.clearTimeout(timer);resolve()}
        })
        wake.current=undefined
      }
      if(i===0)reveal()
      if(!active())return
      window.clearTimeout(indicator.current)
      if(i+1<parts.length)setProgress({id:message.id,count:i+1})
    }
    clear()
  }
  function cancel(turn:ReturnType<typeof begin>){
    if(turn.token===generation.current)clear()
  }
  return {begin,show,cancel,clear,typing,progress}
}
