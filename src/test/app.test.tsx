import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';
import ReceiptDesk from '../ReceiptDesk';
import WasteInsights from '../WasteInsights';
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
  await user.click(screen.getByRole('button',{name:'More'}));
  await user.click(screen.getByRole('button',{name:'Household'}));
  await goBack();expect(pageButton('Recipes')).toHaveClass('active');
  await goBack();expect(pageButton('Home')).toHaveClass('active');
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
  await screen.findByRole('navigation');
  await user.click(screen.getByRole('button',{name:'More'}));expect(screen.getByText('Asha Rao')).toBeInTheDocument();
 });

 it('returns to sign-in with an explanation when the session expires',async()=>{
  let expired=false;stubApi(()=>expired?reply({detail:'expired'},401):undefined);
  const user=userEvent.setup();render(<App/>);
  await screen.findByRole('navigation');expired=true;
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

describe('home and buying advice',()=>{
 const food=(id:number,name:string,subcategory:string,days_remaining:number,status='fresh')=>({id,name,category:'Produce',subcategory,dietary_type:'veg',quantity:2,unit:'pieces',location:'Fridge · shelf',price_inr:0,freshness_days:6,freshness:{days_remaining,status}});
 const recipe=(name:string,ingredients:string[],missing:string[])=>({name,time_minutes:12,meal:'Dinner',dietary_type:'veg',ingredients,instructions:['Cook it.'],available:ingredients.filter(x=>!missing.includes(x)),missing,uses_first:[],match_percent:50,why:''});
 const milk={name:'Milk',category:'Dairy & eggs',subcategory:'Dairy',dietary_type:'veg',location:'Fridge',unit:'L',typical_quantity:1,suggested_quantity:1,on_hand:0,times_finished:3,kind:'usual',reason:'You finish 1 L in about 4 days.',last_bought:'2026-12-01'};

 it('leads with a dish that needs no shopping and counts only food still in date',async()=>{
  stubApi(url=>url.startsWith('/api/inventory')?reply({items:[food(1,'Tomatoes','Vegetables',0,'check_now'),food(2,'Yoghurt','Dairy',-2,'use_by_passed'),food(3,'Apples','Fruit',5)]}):url.startsWith('/api/recipes')?reply({recipes:[recipe('Pasta',['Pasta','Tomatoes'],['Pasta']),recipe('Tomato salad',['Tomatoes'],[])]}):undefined);
  const user=userEvent.setup();render(<App/>);
  expect(await screen.findByRole('heading',{name:'1 food to use today'})).toBeInTheDocument();
  expect(await within(await screen.findByRole('region',{name:'Cook this next'})).findByRole('heading',{name:'Tomato salad'})).toBeInTheDocument();
  // Food past its use-by date is never offered as something to finish.
  expect(screen.getByText('Past its use-by date')).toBeInTheDocument();
  expect(screen.queryByRole('button',{name:'Mark Yoghurt as used up'})).not.toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'See the recipe'}));
  expect(await screen.findByRole('dialog',{name:'Tomato salad'})).toBeInTheDocument();
 });

 it('finds food from the header search',async()=>{
  stubApi(url=>url.startsWith('/api/inventory')?reply({items:[food(1,'Tomatoes','Vegetables',2),food(3,'Apples','Fruit',5)]}):undefined);
  const user=userEvent.setup();render(<App/>);
  await user.type(await screen.findByRole('searchbox',{name:'Search your food or a recipe'}),'appl{Enter}');
  expect(await screen.findByRole('textbox',{name:'Find food'})).toHaveValue('appl');
  expect(screen.getByText('1 item')).toBeInTheDocument();
 });

 it('adds a usual purchase to the kitchen in one tap',async()=>{
  const mock=stubApi((url,init)=>url==='/api/inventory'&&init?.method==='POST'?reply(food(9,'Milk','Dairy',4),201):url.startsWith('/api/inventory')?reply({items:[food(3,'Apples','Fruit',5)]}):url.endsWith('/buying-advice')?reply({items:[milk]}):undefined);
  const user=userEvent.setup();render(<App/>);
  await user.click(await screen.findByRole('button',{name:'Add 1 L of Milk to your kitchen'}));
  await screen.findByText('1 L of Milk added to your kitchen.');
  expect(JSON.parse(mock.mock.calls.find(([url,init])=>url==='/api/inventory'&&init?.method==='POST')![1]!.body as string)).toMatchObject({name:'Milk',quantity:1,unit:'L',subcategory:'Dairy'});
 });

 it('puts the suggested amount on the shopping list',async()=>{
  const oranges={...milk,name:'Oranges',subcategory:'Fruit',unit:'pieces',typical_quantity:8,suggested_quantity:4,kind:'less',reason:'You threw away about half of the last 3 you bought.'};
  const mock=stubApi((url,init)=>url.endsWith('/buying-advice')?reply({items:[oranges,{...milk,kind:'skip',suggested_quantity:0}]}):url==='/api/shopping-list'&&init?.method==='POST'?reply({item:{id:5,name:'Oranges',quantity:4,unit:'pieces',checked:false}},201):undefined);
  const user=userEvent.setup();render(<ShoppingAssistant token="t" onInventoryChange={()=>{}} onNotice={()=>{}}/>);
  expect(await screen.findByText('Skip for now')).toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'Add 4 pieces of Oranges to your list'}));
  expect(await screen.findByText('On your list')).toBeInTheDocument();
  expect(JSON.parse(mock.mock.calls.find(([,init])=>init?.method==='POST')![1]!.body as string)).toMatchObject({name:'Oranges',quantity:4,unit:'pieces'});
 });
});

describe('running low',()=>{
 const tomatoes={name:'Tomatoes',category:'Produce',subcategory:'Vegetables',unit:'pieces',certain:false,every_days:3,suggested_quantity:12,reason:'You buy it about every 3 days. Last time was 2 days ago.',on_list:false};
 const setup=()=>{
  const mock=stubApi((url,init)=>url.endsWith('/still-have')?reply({name:'Tomatoes'},201):url.endsWith('/running-low')?reply({items:[tomatoes]}):url==='/api/shopping-list'&&init?.method==='POST'?reply({item:{id:5,name:'Tomatoes',quantity:12,unit:'pieces',checked:false},purchase_warning:{duplicate:false}},201):undefined);
  render(<ShoppingAssistant token="t" onInventoryChange={()=>{}} onNotice={()=>{}}/>);return mock;
 };

 it('adds the usual amount to the list',async()=>{
  const mock=setup();const user=userEvent.setup();
  await user.click(await screen.findByRole('button',{name:'Add 12 pieces of Tomatoes to your list'}));
  expect(await screen.findByText('On your list')).toBeInTheDocument();
  expect(JSON.parse(mock.mock.calls.find(([,init])=>init?.method==='POST')![1]!.body as string)).toEqual({name:'Tomatoes',quantity:12,unit:'pieces'});
 });

 it('stops asking when there is still some at home',async()=>{
  const mock=setup();const user=userEvent.setup();
  await user.click(await screen.findByRole('button',{name:'Still have some Tomatoes'}));
  await waitFor(()=>expect(screen.queryByText('Running low?')).not.toBeInTheDocument());
  expect(mock.mock.calls.some(([url])=>url.endsWith('/still-have'))).toBe(true);
 });
});

describe('waste insights',()=>{
 const show=(foods:object[])=>{stubApi(url=>url.endsWith('/waste-risk')?reply({items:[]}):url.endsWith('/household-report')?reply({foods,preliminary:false,recorded_events:20,wasted_value_inr:0}):undefined);render(<WasteInsights token="t" onShop={()=>{}}/>);};

 it('leads with the food that is wasted most often',async()=>{
  show([{name:'Curd',subcategory:'Dairy',times_bought:1,wasted_percent:100},{name:'Spinach',subcategory:'Vegetables',times_bought:3,wasted_percent:50}]);
  expect(await screen.findByRole('heading',{name:'50% of your spinach was thrown away'})).toBeInTheDocument();
  expect(screen.getByText('All thrown away')).toBeInTheDocument();
 });

 it('does not blame anyone when food gets used',async()=>{
  show([{name:'Milk',subcategory:'Dairy',times_bought:4,wasted_percent:0}]);
  expect(await screen.findByText('All used')).toBeInTheDocument();
  expect(screen.queryByText(/was thrown away/)).not.toBeInTheDocument();
 });
});
