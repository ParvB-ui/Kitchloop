/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HouseholdSettings from '../HouseholdSettings';
import InventoryWorkspace from '../InventoryWorkspace';
import { fetchAllFoods, mapApiFood } from '../food';
import { ingredientKey } from '../foodInference';

const apiFood=(id:number,freshness={days_remaining:5,status:'fresh'})=>({id,name:`Food ${id}`,category:'Produce',subcategory:'Vegetables',dietary_type:'veg',quantity:1,unit:'pieces',location:'Fridge',price_inr:0,freshness});
const reply=(body:unknown,status=200)=>({ok:status<400,status,json:async()=>body});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

describe('reported bugs stay fixed',()=>{
 it('loads every food when a household has more than one page',async()=>{
  const all=Array.from({length:450},(_,i)=>apiFood(i+1));
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>{const q=new URL(url,'http://test').searchParams;const offset=Number(q.get('offset'));return reply({items:all.slice(offset,offset+Number(q.get('limit')))});}));
  expect(await fetchAllFoods('token')).toHaveLength(450);
 });

 it('says when a use-by date has passed',()=>{
  const food=mapApiFood(apiFood(1,{days_remaining:-3,status:'use_by_passed'}));
  render(<InventoryWorkspace token="t" foods={[food]} onChange={()=>{}} onAdd={()=>{}}/>);
  expect(screen.getByText('Use-by date passed')).toBeInTheDocument();
  expect(screen.queryByText('Fresh for now')).not.toBeInTheDocument();
 });

 it('matches singular and plural ingredient names',()=>{
  expect(ingredientKey('Tomato')).toBe(ingredientKey('tomatoes'));
  expect(ingredientKey('Berry')).toBe(ingredientKey('Berries'));
  expect(ingredientKey('Tomato sauce')).not.toBe(ingredientKey('Tomatoes'));
 });

 it('asks before joining a household would leave food behind',async()=>{
  const user=userEvent.setup();const onJoined=vi.fn();
  const fetchMock=vi.fn(async(url:string,init?:RequestInit)=>{
   if(!url.endsWith('/accept'))return reply({members:[],pending_invites:[]});
   return JSON.parse(init!.body as string).leave_current_household?reply({household:{id:2,name:'Shared home'},role:'member'}):reply({detail:{code:'leaves_food_behind',message:'You will lose access to 4 foods.'}},409);
  });
  vi.stubGlobal('fetch',fetchMock);
  render(<HouseholdSettings token="t" name="Home" onName={()=>{}} onJoined={onJoined}/>);
  await user.type(screen.getByPlaceholderText('Invitation token'),'a-long-invitation-token');
  await user.click(screen.getByRole('button',{name:'Accept invite'}));
  await screen.findByText('You will lose access to 4 foods.');
  expect(onJoined).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button',{name:'Join and leave this food'}));
  await waitFor(()=>expect(onJoined).toHaveBeenCalledOnce());
 });

 it('requests fonts in a format Google Fonts accepts',()=>{
  const css=readFileSync('src/style.css','utf8');
  expect(css).toContain('fonts.googleapis.com');
  expect(css.split('\n')[0]).not.toMatch(/\d+i[&;']/);
 });
});
