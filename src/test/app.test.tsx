import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';
import ReceiptDesk from '../ReceiptDesk';
import ShoppingAssistant from '../ShoppingAssistant';
import { errorText } from '../api';
import { daysLeft, localToday } from '../food';
import { inferFoodDetails, parseQuantity } from '../foodInference';

const ocr=vi.hoisted(()=>({text:''}));
vi.mock('tesseract.js',()=>({createWorker:async()=>({recognize:async()=>({data:{text:ocr.text}}),terminate:async()=>{}})}));

const reply=(body:unknown,status=200)=>({ok:status<400,status,json:async()=>body});
const profile={id:1,name:'Asha Rao',email:'asha@example.test',role:'owner',household:{id:1,name:'Rao home'}};
type Handler=(url:string,init?:RequestInit)=>unknown;
function stubApi(handler:Handler=()=>undefined){
 const mock=vi.fn(async(url:string,init?:RequestInit)=>{
  const custom=handler(url,init);if(custom!==undefined)return custom;
  if(url==='/api/auth/me')return reply(profile);
  if(url==='/api/notifications')return reply({items:[],unread_count:0});
  if(url.startsWith('/api/recipes'))return reply({recipes:[]});
  return reply({items:[],members:[],pending_invites:[]});
 });
 vi.stubGlobal('fetch',mock);return mock;
}
const pageButton=(name:string)=>within(screen.getByRole('navigation')).getByRole('button',{name});
const goBack=()=>act(async()=>{const moved=new Promise(done=>window.addEventListener('popstate',done,{once:true}));window.history.back();await moved;});

beforeEach(()=>{vi.stubGlobal('scrollTo',vi.fn());window.history.pushState(null,'');sessionStorage.setItem('kitchloop-token','token');localStorage.setItem('kitchloop-guide-complete-1','complete');});
afterEach(()=>{cleanup();vi.unstubAllGlobals();sessionStorage.clear();localStorage.clear();});

describe('app shell',()=>{
 it('returns to the previous page on Back and only asks about signing out at the start',async()=>{
  stubApi();const user=userEvent.setup();render(<App/>);
  await user.click(await screen.findByRole('button',{name:'Recipes'}));
  await user.click(pageButton('Household'));
  await goBack();expect(pageButton('Recipes')).toHaveClass('active');
  await goBack();expect(pageButton('Overview')).toHaveClass('active');
  expect(screen.queryByText('Sign out before you leave?')).not.toBeInTheDocument();
  await goBack();expect(screen.getByText('Sign out before you leave?')).toBeInTheDocument();
  await user.keyboard('{Escape}');expect(screen.queryByText('Sign out before you leave?')).not.toBeInTheDocument();
 });

 it('keeps you signed in and offers a retry when the connection fails',async()=>{
  let online=false;stubApi(()=>{if(!online)throw new TypeError('Failed to fetch');});
  const user=userEvent.setup();render(<App/>);
  await screen.findByText(/Could not reach Kitchloop/);
  expect(sessionStorage.getItem('kitchloop-token')).toBe('token');
  online=true;await user.click(screen.getByRole('button',{name:'Try again'}));
  await screen.findByText('Asha Rao');
 });

 it('returns to sign-in with an explanation when the session expires',async()=>{
  let expired=false;stubApi(()=>expired?reply({detail:'expired'},401):undefined);
  const user=userEvent.setup();render(<App/>);
  await screen.findByText('Asha Rao');expired=true;
  await user.click(pageButton('Recipes'));
  await screen.findByText('Your session has expired. Please sign in again.');
  expect(sessionStorage.getItem('kitchloop-token')).toBeNull();
 });

 it('does not add a food twice on a double submit',async()=>{
  const added=vi.fn();
  stubApi((url,init)=>{if(url==='/api/inventory'&&init?.method==='POST'){added();return new Promise(()=>{});}});
  const user=userEvent.setup();render(<App/>);
  await user.click((await screen.findAllByRole('button',{name:'Add food'}))[0]);
  await user.type(screen.getByLabelText('Food name'),'Milk');
  await user.type(screen.getByLabelText('Quantity'),'1{Enter}{Enter}');
  expect(added).toHaveBeenCalledOnce();
 });
});

describe('scanning',()=>{
 async function scan(text:string,mode:string){
  ocr.text=text;const user=userEvent.setup();render(<ReceiptDesk token="t" onDone={()=>{}}/>);
  await user.selectOptions(screen.getByLabelText('What are you scanning?'),mode);
  await user.upload(screen.getByLabelText('Food, receipt, or shopping list photo'),new File(['x'],'shop.png',{type:'image/png'}));
  await user.click(screen.getByRole('button',{name:'Scan photo'}));
  await screen.findByText(/Looks like/);return user;
 }
 const values=(label:string)=>screen.getAllByLabelText(label).map(x=>(x as HTMLInputElement).value);

 it('reads quantities and units from a handwritten-style list',async()=>{
  stubApi();await scan('2 litres milk\nRice 5kg\nEggs x 12\n500 g paneer','list');
  expect(values('Quantity')).toEqual(['2','5','12','500']);
  expect(values('Unit')).toEqual(['L','kg','pieces','g']);
 });

 it('keeps the unit and chosen group when a name is corrected, and does not upload a readable photo',async()=>{
  const mock=stubApi(url=>url.endsWith('/upload')?reply({id:1,suggested_items:[{name:'Panner',quantity:500,unit:'g',price_inr:90,category:'Other',subcategory:'Other',dietary_type:'unspecified',location:'Pantry'}]},201):undefined);
  const user=await scan('Panner 90','receipt');
  expect((mock.mock.calls[0][1]!.body as FormData).has('file')).toBe(false);
  await user.selectOptions(screen.getByLabelText('Food group'),'Leftovers');
  await user.clear(screen.getByLabelText('Food name'));await user.type(screen.getByLabelText('Food name'),'Paneer');
  expect(values('Unit')).toEqual(['g']);expect(values('Food group')).toEqual(['Leftovers']);
 });
});

it('starts each purchase with an empty price and sends suggested details',async()=>{
 const items=[{id:1,name:'Milk',quantity:1,unit:'L',checked:false},{id:2,name:'Rice',quantity:1,unit:'kg',checked:false}];
 const mock=stubApi(url=>url==='/api/shopping-list'?reply({items}):url.endsWith('/purchase')?reply({purchase:{name:'Milk'},item:{location:'Fridge'}},201):undefined);
 const user=userEvent.setup();render(<ShoppingAssistant token="t" onInventoryChange={()=>{}} onNotice={()=>{}}/>);
 const buttons=await screen.findAllByRole('button',{name:'Record purchase'});
 await user.click(buttons[1]);await user.type(screen.getByLabelText(/Price paid/),'99');await user.click(screen.getByRole('button',{name:'Cancel'}));
 await user.click(buttons[0]);expect(screen.getByLabelText(/Price paid/)).toHaveValue(null);
 await user.click(screen.getByRole('button',{name:'Add to inventory'}));
 await waitFor(()=>expect(screen.queryByLabelText(/Price paid/)).not.toBeInTheDocument());
 expect(JSON.parse(mock.mock.calls.find(([url])=>url.endsWith('/purchase'))![1]!.body as string)).toMatchObject({price_inr:0,subcategory:'Dairy',location:'Fridge'});
});

describe('food helpers',()=>{
 it.each([['Peanut butter','Oils & condiments','Pantry'],['Vegetable oil','Oils & condiments','Pantry'],['Tomato sauce','Oils & condiments','Pantry'],['Black pepper','Spices','Pantry'],['Coconut milk','Canned & packaged','Pantry'],['Frozen chicken','Poultry','Freezer'],['Berries','Fruit','Fridge'],['Potatoes','Vegetables','Fridge'],['Chicken masala','Poultry','Fridge']])('files %s under %s',(name,subcategory,location)=>{
  expect(inferFoodDetails(name)).toMatchObject({subcategory,location});
 });
 it('understands common quantities',()=>{
  expect(parseQuantity('200gm')).toEqual({quantity:200,unit:'g'});
  expect(parseQuantity('.5 kg')).toEqual({quantity:.5,unit:'kg'});
  expect(parseQuantity('2',inferFoodDetails('Paneer').unit)).toEqual({quantity:2,unit:'pack'});
  expect(parseQuantity('2 oranges')).toBeNull();expect(parseQuantity('0')).toBeNull();
 });
 it('uses the calendar date on this device',()=>expect(localToday(new Date(2026,11,30,0,30))).toBe('2026-12-30'));
 it('describes days in words',()=>expect([-2,0,1,5].map(daysLeft)).toEqual(['2 days past the freshness estimate','freshness estimate ends today','about 1 day left','about 5 days left']));
 it('turns every API error shape into a sentence',()=>{
  expect(errorText([{loc:['body','unit'],msg:'Too long'}],'x')).toBe('unit: Too long');
  expect(errorText({message:'Hello'},'x')).toBe('Hello');expect(errorText(undefined,'x')).toBe('x');
 });
});
