import {useEffect,useState} from 'react'
import type {Emotion} from './main'

const variants=['happy','excited','sad','angry','tired','anxious','embarrassed']

export function sceneFor(emotion?:Emotion){
  const state=emotion?.immediate_reaction || emotion?.current_emotion
  return state&&variants.includes(state)?state:'base'
}

export function Scene({id,emotion}:{id:string,emotion?:Emotion}){
  const [ready,setReady]=useState(false)
  const [loaded,setLoaded]=useState<string[]>([])
  const target=sceneFor(emotion)
  const [failed,setFailed]=useState<string[]>([])
  const [shown,setShown]=useState('base')
  useEffect(()=>{
    if(target==='base'||failed.includes(target))setShown('base')
    else if(loaded.includes(target))setShown(target)
  },[target,failed,loaded])
  return <div className="art" aria-hidden="true">
    <img src={'/characters/'+id+'/base.png'} alt="" onLoad={()=>setReady(true)}/>
    {ready&&variants.map(name=><img key={name} fetchPriority={target===name?'high':'low'}
      src={'/characters/'+id+'/'+name+'.png'} alt=""
      onLoad={()=>setLoaded(prev=>[...prev,name])}
      onError={()=>setFailed(prev=>[...prev,name])}
      className={shown===name?'shown':'variant'}/>)}
  </div>
}
