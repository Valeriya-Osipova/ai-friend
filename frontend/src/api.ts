export type Character = {id:string, surname:string, traits:string[], interests:string[], name:string, city:string, country:string, age:number, job:string, bio:string, suggestions:string[]}
export type News={id:number,title:string,source:string,url:string,published:string,fetched:string,archive:boolean,stale:boolean}
export type Send = {news_id?:number,text:string, client_message_id:string}
export type Message = Send & {news?:News,parts?:string[]|null, id:number, author:string, created_at:string, status:string, error:string|null}

export async function api<T>(path:string, body?:Record<string,never> | Send | {hours:number,request_id:string}):Promise<T> {
  const res = await fetch('/api/'+path, body && {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  })
  if (!res.ok) {
    const detail = (await res.json().catch(()=>({})))?.detail
    throw new Error(typeof detail==='string' ? detail : 'Сервер недоступен')
  }
  return res.json()
}

export type Provider = {
  state: 'demo' | 'unchecked' | 'connected' | 'configuration_error' | 'connection_error'
  detail: string
}

export type Social={enabled:boolean,label:string,paid:boolean,unread:number,typing:number,poll:number}
export type Conversation = {social:Social,id:string, name:string, last:Message|null}
