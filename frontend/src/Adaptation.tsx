import {Explanation} from './Explanation'
import { useEffect, useRef, useState } from 'react'
import './adaptation.css'

type Vote = {rating:number, reason:string|null}
type Change = {parameter:string, previous:number, current:number, reason:string}
type Settings = {
  labels:Record<string,string>
  limits:Record<string,[number,number,number]>
  values:Record<string,number>
  votes:Record<number,Vote>
  reasons:Record<string,string>
  history:Change[]
}

export function useAdaptation(path:string, revision:number){
  const [data,setData]=useState<Settings>()
  const [error,setError]=useState('')
  const [saving,setSaving]=useState(false)
  const version=useRef(0)
  async function request(method='GET', body?:object, suffix=''){
    const id=++version.current
    if(method!=='GET')setSaving(true)
    try{
      const response=await fetch('/api/'+path+'/adaptation'+suffix,{
        method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
      })
      const result=await response.json()
      if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'Не удалось сохранить')
      if(id===version.current){setData(result);setError('')}
    }catch(e){
      if(id===version.current)setError(e instanceof Error?e.message:'Ошибка связи')
    }finally{if(method!=='GET')setSaving(false)}
  }
  useEffect(()=>{if(revision>=0)void request()},[path,revision])
  return {data,error,saving,request,path}
}

type Controller=ReturnType<typeof useAdaptation>

export function Rating({settings,id,disabled}:{settings:Controller,id:number,disabled:boolean}){
  const {data,saving,request}=settings
  const vote=data?.votes[id]
  const rate=(rating:number,reason:string|null=null)=>request('PUT',{rating,reason},'/'+id)
  return <div className="rating">
    {data&&[1,-1].map(score=><button type="button" key={score} disabled={disabled||saving}
      aria-label={score===1?'Нравится':'Не нравится'} aria-pressed={vote?.rating===score}
      onClick={()=>rate(vote?.rating===score?0:score)}>{score===1?'👍':'👎'}</button>)}
    {data&&vote?.rating===-1&&<select aria-label="Причина оценки" disabled={saving||disabled}
      value={vote.reason||''} onChange={e=>rate(-1,e.target.value||null)}>
      <option value="">Без причины</option>
      {Object.entries(data.reasons).map(([key,title])=><option key={key} value={key}>{title}</option>)}
    </select>}
    <Explanation url={'/api/'+settings.path+'/messages/'+id+'/explanation'}/>
  </div>
}

function impact(change:Change){
  const up=change.current>change.previous
  const effects:Record<string,string[]> = {
    length:['Ответы обычно короче','В ответах может быть больше деталей'],
    questions:['Меньше встречных вопросов','Чаще задаёт вопросы'],
    initiative:['Реже начинает разговор','Охотнее пишет первым'],
    emoji:['Реже использует эмодзи','Чаще добавляет эмодзи'],
    humor:['Реже шутит','Охотнее шутит, когда это уместно']
  }
  return effects[change.parameter]?.[Number(up)] ?? (up?'Чаще выбирает эту тему':'Реже выбирает эту тему')
}

function Slider({name,value,limits,disabled,save}:{
  name:string,value:number,limits:[number,number,number],disabled:boolean,save:(n:number)=>void
}){
  const [draft,setDraft]=useState(value)
  useEffect(()=>setDraft(value),[value])
  function commit(input:HTMLInputElement){
    if(input.valueAsNumber!==value)save(input.valueAsNumber)
  }
  return <label>{name} · {Math.round(draft*100)}%
    <small>Обычно {Math.round(limits[0]*100)}% · границы {Math.round(limits[1]*100)}–{Math.round(limits[2]*100)}%</small>
    <input type="range" min={limits[1]} max={limits[2]} step="0.01" disabled={disabled}
      value={draft} onChange={e=>setDraft(e.target.valueAsNumber)}
      onPointerUp={e=>commit(e.currentTarget)} onKeyUp={e=>commit(e.currentTarget)}
      onPointerCancel={()=>setDraft(value)}/>
  </label>
}

export function Communication({settings,disabled}:{settings:Controller,disabled:boolean}){
  const {data,error,saving,request}=settings
  const locked=disabled||saving
  return <div className="communication">
    {error&&<div role="alert">{error} <button onClick={()=>request()}>Обновить</button></div>}
    <details>
      <summary>Настройки общения</summary>
      {data&&<>
        <p>Характер задаёт границы настроек. Настроение и ситуация тоже влияют на стиль.</p>
        {Object.keys(data.labels).map(p=><Slider key={p+error} name={data.labels[p]}
          value={data.values[p]} limits={data.limits[p]} disabled={locked}
          save={value=>void request('PATCH',{parameter:p,value})}/>)}
        <small>Инициативность действует при включённых самостоятельных сообщениях.</small>
        <h3>Темы по приоритету</h3>
        {Object.keys(data.values).filter(p=>!data.labels[p]).sort((a,b)=>data.values[b]-data.values[a])
          .map(p=><Slider key={p+error} name={p} value={data.values[p]} limits={data.limits[p]}
            disabled={locked} save={value=>void request('PATCH',{parameter:p,value})}/>)}
        <h3>Последние изменения</h3>
        {!data.history.length&&<p>Пока без изменений</p>}
        {data.history.map((item,i)=><p key={i}>{data.labels[item.parameter]||item.parameter} · {Math.round(item.previous*100)}% → {Math.round(item.current*100)}%<br/>{item.reason}. {impact(item)}.</p>)}
        <button disabled={locked} onClick={()=>{
          if(confirm('Вернуть настройки этого персонажа к исходным и снять оценки? Переписка и память сохранятся.'))void request('DELETE')
        }}>Сбросить адаптацию</button>
      </>}
    </details>
  </div>
}
