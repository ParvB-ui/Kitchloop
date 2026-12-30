import { useEffect, useState } from 'react';
import { Bell, Check, ShoppingBasket, X } from 'lucide-react';
import { useEscape } from './useEscape';
import { apiFetch, readJson } from './api';
type Alert={id:number;item_id:number|null;kind:string;title:string;message:string;read:boolean;created_at:string};
export default function NotificationCenter({token,onShop}:{token:string;onShop:()=>void}){
 const [open,setOpen]=useState(false);const [items,setItems]=useState<Alert[]>([]);const [unread,setUnread]=useState(0);const [error,setError]=useState('');
 async function load(){try{const r=await apiFetch('/api/notifications',{headers:{Authorization:`Bearer ${token}`}});if(!r.ok)throw new Error('Reminders are unavailable.');const d=await readJson(r);setItems(d.items);setUnread(d.unread_count);setError('');}catch(e){setError(e instanceof Error?e.message:'Could not load reminders.');}}
 useEffect(()=>{void load();
  // The evening reminder should appear even if the app was left open since the morning.
  const check=()=>{if(!document.hidden)void load();};document.addEventListener('visibilitychange',check);return()=>document.removeEventListener('visibilitychange',check);
 },[token]);
 useEscape(open,()=>setOpen(false));
 async function markRead(id:number){try{const r=await apiFetch(`/api/notifications/${id}/read`,{method:'PATCH',headers:{Authorization:`Bearer ${token}`}});if(r.ok){setItems(v=>v.map(x=>x.id===id?{...x,read:true}:x));setUnread(v=>Math.max(0,v-1));}}catch(e){setError(e instanceof Error?e.message:'Could not update this reminder.');}}
 async function dismiss(id:number){try{const r=await apiFetch(`/api/notifications/${id}`,{method:'DELETE',headers:{Authorization:`Bearer ${token}`}});if(r.ok){const row=items.find(x=>x.id===id);setItems(v=>v.filter(x=>x.id!==id));if(row&&!row.read)setUnread(v=>Math.max(0,v-1));}}catch(e){setError(e instanceof Error?e.message:'Could not dismiss this reminder.');}}
 return <div className="notification-wrap"><button className="icon-button notification" onClick={()=>{const next=!open;setOpen(next);if(next)void load();}} aria-label={`View reminders${unread?`, ${unread} unread`:''}`} aria-expanded={open}><Bell size={18}/>{unread>0&&<i/>}</button>{open&&<section className="notification-popover" aria-label="Household reminders"><div className="notification-head"><div><h2>Reminders</h2></div><button className="icon-button" onClick={()=>setOpen(false)} aria-label="Close reminders"><X size={16}/></button></div>{error&&<p className="module-error">{error}</p>}{items.map(item=><article className={`notification-item ${item.read?'read':''}`} key={item.id}><span className={`notification-dot ${item.kind==='use_by'?'urgent':''}`}/><div><b>{item.title}</b><p>{item.message}</p><small>{new Date(item.created_at).toLocaleDateString()}</small><div className="notification-actions">{item.kind==='running_low'&&<button onClick={()=>{setOpen(false);void markRead(item.id);onShop();}}><ShoppingBasket size={14}/>See what’s low</button>}{!item.read&&<button onClick={()=>void markRead(item.id)}><Check size={12}/>Mark read</button>}<button onClick={()=>void dismiss(item.id)}><X size={12}/>Dismiss</button></div></div></article>)}{!error&&!items.length&&<div className="notification-empty">Nothing to check at the moment.</div>}</section>}</div>;
}
