import {useState} from 'react'
import type {Emotion} from './main'

export function sceneFor(emotion?:Emotion){
  const state=emotion?.immediate_reaction || emotion?.current_emotion
  return state==='angry'||state==='sad'?state:'base'
}

export function Scene({id,emotion}:{id:string,emotion?:Emotion}){
  const [ready,setReady]=useState(false)
  const [loaded,setLoaded]=useState<string[]>([])
  const target=sceneFor(emotion)
  return <div className="art" aria-hidden="true">
    <img src={'/characters/'+id+'/base.png'} alt="" onLoad={()=>setReady(true)}/>
    {ready&&['angry','sad'].map(name=><img key={name}
      src={'/characters/'+id+'/'+name+'.png'} alt=""
      onLoad={()=>setLoaded(prev=>[...prev,name])}
      onError={()=>setLoaded(prev=>prev.filter(item=>item!==name))}
      className={target===name&&loaded.includes(name)?'shown':'variant'}/>)}
  </div>
}
