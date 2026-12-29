import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Activity, Apple, ArrowRight, Check, CircleHelp, Clock3, CookingPot, FileText, Home, Leaf, LogOut, Menu, Moon, Plus, ScanLine, Settings2, ShoppingBasket, Sparkles, Sun, TriangleAlert, Users, X } from 'lucide-react';
import HouseholdSettings from './HouseholdSettings';
import ReceiptDesk from './ReceiptDesk';
import NotificationCenter from './NotificationCenter';
import WasteInsights from './WasteInsights';
import ShoppingAssistant from './ShoppingAssistant';
import InventoryWorkspace from './InventoryWorkspace';
import RecipeDiscovery from './RecipeDiscovery';
import ProductTour, { type TourPage } from './ProductTour';
import { apiFetch, errorText, readJson, SESSION_EXPIRED } from './api';
import { daysLeft, fetchAllFoods, localToday, mapApiFood, type Food } from './food';
import { useEscape } from './useEscape';
import { inferFoodDetails, ingredientKey, parseQuantity } from './foodInference';
const ImpactAnalytics=lazy(()=>import('./ImpactAnalytics'));

type Page=TourPage;
type HistoryEntry={kitchloopPage?:Page}|null;
const nav: {name:Page;icon:typeof Home}[]=[{name:'Overview',icon:Home},{name:'My food',icon:Apple},{name:'Eat first',icon:Clock3},{name:'Waste insights',icon:Activity},{name:'Recipes',icon:CookingPot},{name:'Shopping list',icon:ShoppingBasket},{name:'Your impact',icon:Leaf},{name:'Receipt scan',icon:FileText},{name:'Household',icon:Users}];
const recipes=[{name:'Spinach & paneer bhurji',time:'20 min',tags:['Dinner','One pan'],uses:['Baby spinach','Paneer','Tomatoes','Coriander'],about:'A quick, comforting scramble that gives your spinach a very good reason to be used today.'},{name:'Green chutney toast',time:'12 min',tags:['Lunch','Quick'],uses:['Coriander','Sourdough bread','Curd'],about:'Bright coriander chutney with a cooling curd swirl, piled onto toasted sourdough.'},{name:'Tomato dal',time:'30 min',tags:['Dinner','Comfort food'],uses:['Tomatoes','Cooked dal','Coriander'],about:'Turn last night’s dal into a fresh, tangy bowl with ripe tomatoes and herbs.'},{name:'Banana lassi',time:'5 min',tags:['Breakfast','No cook'],uses:['Bananas','Curd'],about:'A cool, gently sweet breakfast that makes those ripe bananas count.'}];
const TOKEN_KEY='kitchloop-token';
/** The page stored in the current browser-history entry, or null before the app's first entry. */
function historyPage():Page|null{
 const saved=(window.history.state as HistoryEntry)?.kitchloopPage;
 return nav.find(entry=>entry.name===saved)?.name??null;
}
function App(){
 const [apiToken,setApiToken]=useState(()=>sessionStorage.getItem(TOKEN_KEY)??'');
 const [loadState,setLoadState]=useState<'loading'|'ready'|'failed'>('loading');
 const [loadError,setLoadError]=useState('');
 const [profileName,setProfileName]=useState('');
 const [profileRole,setProfileRole]=useState('member');
 const [profileId,setProfileId]=useState<number|string|null>(null);
 const [householdName,setHouseholdName]=useState('');
 const [foods,setFoods]=useState<Food[]>([]);
 const [page,setPage]=useState<Page>(()=>historyPage()??'Overview');
 const [tourStartRequest,setTourStartRequest]=useState(0);
 const [darkMode,setDarkMode]=useState(()=>localStorage.getItem('kitchloop-theme')==='dark');
 const [mobile,setMobile]=useState(false);
 const [dialog,setDialog]=useState(false);
 const [newName,setNewName]=useState('');
 const [newQty,setNewQty]=useState('');
 const [adding,setAdding]=useState(false);
 const [notice,setNotice]=useState('');
 const [showExitPrompt,setShowExitPrompt]=useState(false);
 const [authLoading,setAuthLoading]=useState(false);
 const [authError,setAuthError]=useState('');
 const [authMode,setAuthMode]=useState<'login'|'register'>('login');
 const [authName,setAuthName]=useState('');
 const [email,setEmail]=useState('');
 const [password,setPassword]=useState('');
 const exitInProgress=useRef(false);
 const noticeTimer=useRef(0);
 const finishing=useRef(new Set<number>());
 const currentToken=useRef(apiToken);
 const currentPage=useRef(page);
 useEffect(()=>{currentToken.current=apiToken;currentPage.current=page;});

 const flash=useCallback((message:string)=>{
  window.clearTimeout(noticeTimer.current);
  setNotice(message);
  noticeTimer.current=window.setTimeout(()=>setNotice(''),4000);
 },[]);

 const loadHousehold=useCallback(async(token:string)=>{
  const [response,items]=await Promise.all([apiFetch('/api/auth/me',{headers:{Authorization:`Bearer ${token}`}}),fetchAllFoods(token)]);
  const profile=await readJson(response);
  if(!response.ok)throw new Error(errorText(profile.detail,'Could not open your kitchen. Please try again.'));
  if(currentToken.current!==token)return;
  setHouseholdName(profile.household.name);setProfileName(profile.name);setProfileRole(profile.role);setProfileId(profile.id);
  setFoods(items);setLoadState('ready');
 },[]);
 const openKitchen=useCallback(async(token:string)=>{
  setLoadState('loading');
  try{await loadHousehold(token);}
  catch(error){if(currentToken.current===token){setLoadError(error instanceof Error?error.message:'Could not open your kitchen.');setLoadState('failed');}}
 },[loadHousehold]);
 const refresh=()=>void loadHousehold(apiToken).catch(error=>flash(error instanceof Error?error.message:'Could not refresh your kitchen.'));
 useEffect(()=>{if(apiToken)void openKitchen(apiToken);},[apiToken,openKitchen]);

 async function signIn(demo=false){
  setAuthError('');setAuthLoading(true);
  try{
   const post=(url:string,body:object)=>apiFetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(demo)await post('/api/demo/seed',{});
   const response=demo?await post('/api/auth/login',{email:'demo@kitchloop.local',password:'LoopDemo!2026'})
    :authMode==='register'?await post('/api/auth/register',{name:authName,email,password,household:householdName.trim()||'My household'})
    :await post('/api/auth/login',{email,password});
   const body=await readJson(response);
   if(!response.ok)throw new Error(errorText(body.detail,'Could not sign in. Please try again.'));
   sessionStorage.setItem(TOKEN_KEY,body.access_token);
   setPassword('');setLoadState('loading');setApiToken(body.access_token);
  }catch(error){setAuthError(error instanceof Error?error.message:'Could not sign in. Please try again.');}
  finally{setAuthLoading(false);}
 }
 const signOut=useCallback(()=>{
  sessionStorage.removeItem(TOKEN_KEY);
  if(historyPage())window.history.replaceState({kitchloopPage:'Overview'},'');
  setApiToken('');setProfileName('');setProfileId(null);setFoods([]);setHouseholdName('');setPage('Overview');setDialog(false);setShowExitPrompt(false);setMobile(false);setNotice('');setAuthMode('login');setEmail('');setPassword('');setAuthError('');
 },[]);
 function signOutAndExit(){exitInProgress.current=true;signOut();window.history.go(-2);}
 useEffect(()=>{
  const onExpired=()=>{if(!currentToken.current)return;signOut();setAuthError('Your session has expired. Please sign in again.');};
  window.addEventListener(SESSION_EXPIRED,onExpired);
  return()=>window.removeEventListener(SESSION_EXPIRED,onExpired);
 },[signOut]);

 // Each page is a history entry, so Back returns to the previous page. Going back past the
 // first page would leave the app, so that is where we ask about signing out.
 const openPage=useCallback((next:Page)=>{
  setMobile(false);
  if(historyPage()!==next)window.history.pushState({kitchloopPage:next},'');
  setPage(next);window.scrollTo(0,0);
 },[]);
 const navigateTourPage=useCallback((next:Page)=>{window.history.replaceState({kitchloopPage:next},'');setPage(next);},[]);
 useEffect(()=>{
  if(!apiToken)return;
  exitInProgress.current=false;
  if(!historyPage())window.history.pushState({kitchloopPage:currentPage.current},'');
  const onPopState=()=>{
   if(exitInProgress.current)return;
   setDialog(false);setMobile(false);
   const previous=historyPage();
   if(previous){setPage(previous);setShowExitPrompt(false);return;}
   window.history.pushState({kitchloopPage:currentPage.current},'');
   setShowExitPrompt(true);
  };
  window.addEventListener('popstate',onPopState);
  return()=>window.removeEventListener('popstate',onPopState);
 },[apiToken]);
 useEffect(()=>{document.documentElement.dataset.theme=darkMode?'dark':'light';localStorage.setItem('kitchloop-theme',darkMode?'dark':'light');},[darkMode]);
 useEscape(dialog,()=>setDialog(false));
 useEscape(showExitPrompt,()=>setShowExitPrompt(false));

 const byDays=useMemo(()=>[...foods].sort((a,b)=>a.days-b.days),[foods]);
 const urgent=byDays.filter(f=>f.state==='urgent');
 const priorityFoods=byDays.filter(f=>f.state!=='fresh');
 const saved=foods.filter(f=>f.state!=='urgent').reduce((total,f)=>total+f.price,0).toLocaleString('en-IN',{maximumFractionDigits:2});
 const dateLabel=new Intl.DateTimeFormat('en-IN',{weekday:'long',day:'numeric',month:'long'}).format(new Date());
 const suggestedFood=inferFoodDetails(newName);
 const parsedQuantity=parseQuantity(newQty,suggestedFood.unit);
 const openAddFood=()=>{setNewName('');setNewQty('');setDialog(true);};

 async function addFood(){
  if(adding)return;
  if(!newName.trim()||!parsedQuantity){flash('Enter a food name and a quantity, such as 2 or 500 g.');return;}
  setAdding(true);
  try{
   const response=await apiFetch('/api/inventory',{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${apiToken}`},body:JSON.stringify({name:newName.trim(),...suggestedFood,...parsedQuantity,price_inr:0,purchased_on:localToday()})});
   const data=await readJson(response);
   if(!response.ok)throw new Error(errorText(data.detail,'Could not add this food.'));
   const item=mapApiFood(data,'Today');
   setFoods(v=>[item,...v]);setNewName('');setNewQty('');setDialog(false);
   flash(`${item.name} added to ${item.place}. Group and storage were suggested from its name.`);
  }catch(error){flash(error instanceof Error?error.message:'Could not add this food.');}
  finally{setAdding(false);}
 }
 async function finish(f:Food){
  if(finishing.current.has(f.id))return;
  finishing.current.add(f.id);
  try{
   const response=await apiFetch(`/api/inventory/${f.id}/consume`,{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${apiToken}`},body:JSON.stringify({quantity:f.qty,note:'Recorded from Kitchloop'})});
   const data=await readJson(response);
   if(!response.ok)throw new Error(errorText(data.detail,'Could not record this food outcome.'));
   setFoods(v=>data.remaining<=0?v.filter(x=>x.id!==f.id):v.map(x=>x.id===f.id?mapApiFood(data.item):x));
   flash(`${f.name} marked as finished.`);
  }catch(error){flash(error instanceof Error?error.message:'Could not record this food outcome.');}
  finally{finishing.current.delete(f.id);}
 }
 if(!apiToken)return <div className="auth-shell"><section className="auth-panel"><div className="auth-brand"><span className="brandmark"><span/><span/><span/></span><b>kitchloop</b></div><span className="eyebrow">A MORE THOUGHTFUL KITCHEN</span><h1>Make what’s at home<br/><em>go a little further.</em></h1><p className="subtitle">Keep track of what you have, find what to use next, and make the next shop count.</p><form onSubmit={e=>{e.preventDefault();void signIn()}}>{authMode==='register'&&<><label>Your name<input autoComplete="name" value={authName} onChange={e=>setAuthName(e.target.value)} required minLength={1} maxLength={100}/></label><label>Household name<input value={householdName} onChange={e=>setHouseholdName(e.target.value)} maxLength={100} placeholder="My household"/></label></>}<label>Email<input type="email" autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} required/></label><label>Password<input type="password" autoComplete={authMode==='login'?'current-password':'new-password'} value={password} onChange={e=>setPassword(e.target.value)} required minLength={authMode==='register'?10:1}/></label>{authError&&<p className="auth-error" role="alert">{authError}</p>}<button className="add-button auth-submit" disabled={authLoading}>{authLoading?'Connecting…':authMode==='login'?'Sign in':'Create household'}</button></form><button className="auth-switch" onClick={()=>{setAuthMode(authMode==='login'?'register':'login');setAuthError('')}}>{authMode==='login'?'New to Kitchloop? Create an account':'Already have an account? Sign in'}</button>{import.meta.env.DEV&&<><div className="auth-divider"><span>OR TAKE A LOOK AROUND</span></div><button className="demo-button" onClick={()=>void signIn(true)} disabled={authLoading}>Open the sample kitchen <ArrowRight size={15}/></button></>}<small className="auth-foot">Your kitchen stays private to your household. Freshness reminders are estimates, not food-safety advice.</small></section></div>;
 if(loadState!=='ready')return <div className="auth-shell"><section className="auth-panel"><div className="auth-brand"><span className="brandmark"><span/><span/><span/></span><b>kitchloop</b></div>{loadState==='loading'?<p className="subtitle" role="status">Opening your kitchen…</p>:<><p className="auth-error" role="alert">{loadError}</p><button className="add-button auth-submit" onClick={()=>void openKitchen(apiToken)}>Try again</button><button className="auth-switch" onClick={signOut}>Sign out</button></>}</section></div>;
 return <div className="app-shell">
  <aside className={`sidebar ${mobile?'show':''}`}><button className="brand" onClick={()=>openPage('Overview')}><span className="brandmark"><span/><span/><span/></span><span><b>kitchloop</b><small>YOUR HOUSEHOLD, IN SEASON</small></span></button>
   <div className="household"><div className="household-mark">{(householdName||'K').slice(0,1).toUpperCase()}</div><div><b>{householdName||'My household'}</b><small>Home kitchen</small></div></div>
   <div className="nav-label">YOUR KITCHEN</div><nav>{nav.map(({name,icon:Icon})=><button key={name} className={`nav-item ${page===name?'active':''}`} onClick={()=>{openPage(name)}}><Icon size={17} strokeWidth={1.8}/><span>{name}</span>{name==='Eat first'&&urgent.length>0&&<i>{urgent.length}</i>}</button>)}</nav>
   <div className="sidebar-bottom"><div className="week-note"><span className="leaf-icon"><Leaf size={15}/></span><p><b>A little less wasted.</b><small>Tracked food value: <strong>₹{saved}</strong> in fresh items.</small></p></div><button className="nav-item subtle" onClick={()=>{openPage('Household')}}><Settings2 size={16}/>Household settings</button><button className="nav-item subtle" onClick={()=>{openPage('Receipt scan')}}><FileText size={16}/>Add a receipt</button><button className="nav-item subtle" onClick={()=>{setTourStartRequest(v=>v+1);setMobile(false)}}><CircleHelp size={16}/>Help & product guide</button><div className="user-row"><div className="avatar">{profileName.split(" ").map(x=>x[0]).slice(0,2).join("")||"K"}</div><div><b>{profileName||"Home cook"}</b><small>Household {profileRole}</small></div></div><button className="sign-out-button" onClick={signOut}><LogOut size={15}/>Sign out</button></div>
  </aside>
  {mobile&&<button className="scrim" aria-label="Close navigation" onClick={()=>setMobile(false)}/>}
  <main className="main"><header className="topbar"><button className="mobile-menu icon-button" aria-label="Open menu" onClick={()=>setMobile(true)}><Menu size={19}/></button><div className="breadcrumb">{householdName||'My household'} <span>/</span> <strong>{page}</strong></div><div className="top-actions"><span className="date-label">{dateLabel}</span><button data-tour="appearance" className="icon-button theme-toggle" onClick={()=>setDarkMode(v=>!v)} aria-label={`Switch to ${darkMode?'light':'dark'} appearance`} title={`${darkMode?'Light':'Dark'} appearance`}>{darkMode?<Sun size={17}/>:<Moon size={17}/>}</button><span data-tour="notifications" className="notification-tour-anchor"><NotificationCenter token={apiToken}/></span><button data-tour="add-food" className="add-button" onClick={openAddFood}><Plus size={17}/>Add food</button></div></header>
  <div className="content">
   {page==='Recipes'&&<><PageHead kicker="COOK WHAT YOU HAVE" title="A good meal, already in reach." sub="Recipes matched against your household inventory, with soon-to-use ingredients given priority."/><div data-tour="recipes"><RecipeDiscovery token={apiToken} onNotice={flash}/></div></>}
   {page==='My food'&&<><PageHead kicker="YOUR KITCHEN" title="My food" sub="Edit what you have and record what gets used or thrown away." action={<button className="add-button" onClick={openAddFood}><Plus size={16}/>Add food</button>}/><div data-tour="my-food"><InventoryWorkspace token={apiToken} foods={foods} onChange={setFoods} onAdd={openAddFood}/></div></>}
   {page==='Eat first'&&<><PageHead kicker="A GENTLE NUDGE" title="Eat these first" sub="Items that may need attention according to their freshness estimates."/><div className="attention-banner"><Clock3 size={17}/><span>These reminders help you decide what to check. They are not food-safety advice.</span></div><div data-tour="eat-first"><InventoryWorkspace token={apiToken} foods={foods} onChange={setFoods} onAdd={openAddFood} priority/><h2 className="subhead">Ideas for using what you have</h2><RecipeCards foods={foods} onOpen={()=>openPage('Recipes')}/></div></>}
   {page==='Shopping list'&&<><PageHead kicker="THE NEXT SHOP" title="A lighter shopping list." sub="Check your kitchen before buying. Log what you picked up or what you chose to leave behind."/><div data-tour="shopping"><ShoppingAssistant token={apiToken} onInventoryChange={refresh} onNotice={flash}/></div></>}
   {page==='Waste insights'&&<><PageHead kicker="HOUSEHOLD PATTERNS" title="The waste you didn’t see." sub="Evidence from what your household actually records, with clear confidence labels."/><div data-tour="insights"><WasteInsights token={apiToken}/></div></>}
   {page==='Your impact'&&<><PageHead kicker="RECORDED KITCHEN HISTORY" title="Your kitchen, in context." sub="See what was purchased, used, wasted and marked as a purchase avoided."/><div data-tour="impact"><Suspense fallback={<div className="panel analytics-loading">Loading your kitchen history…</div>}><ImpactAnalytics token={apiToken}/></Suspense></div></>}
   {page==='Receipt scan'&&<><PageHead kicker="PURCHASES, WITHOUT RE-TYPING" title="Receipt review" sub="Upload a receipt, check the extracted text, then choose what actually belongs in your kitchen."/><div data-tour="receipt"><ReceiptDesk token={apiToken} onDone={refresh}/></div></>}
   {page==='Household'&&<><PageHead kicker="SHARED KITCHEN" title="Household settings" sub="Keep your household name, members and invitations in one place."/><div data-tour="household"><HouseholdSettings token={apiToken} name={householdName} onName={setHouseholdName} onJoined={refresh}/></div></>}
   {page==='Overview'&&<><div className="welcome-row" data-tour="overview"><div><div className="eyebrow"><span className="eyebrow-dot"/>{dateLabel.toUpperCase()}</div><h1>A little more <em>in the loop.</em></h1><p className="subtitle">Here’s what’s happening in your kitchen today.</p></div><div className="welcome-actions"><button className="text-button" onClick={()=>openPage('My food')}>View all food <ArrowRight size={15}/></button><button className="add-button" data-tour="scan-home" onClick={()=>openPage('Receipt scan')}><ScanLine size={15}/>Scan a photo</button></div></div>
    {priorityFoods.length>0?<div className="today-line"><div className="today-icon"><Sparkles size={17}/></div><div><b>{priorityFoods.length===1?`${priorityFoods[0].name} may need attention.`:`${priorityFoods.length} foods may need attention.`}</b><span>Based on your kitchen’s freshness estimates. Check the items before deciding what to use.</span></div><button onClick={()=>openPage('Eat first')}>Review food <ArrowRight size={14}/></button></div>:foods.length===0?<div className="today-line empty-kitchen-callout"><div className="today-icon"><Apple size={17}/></div><div><b>Your kitchen is ready for its first item.</b><span>Add what you have at home to get suggestions based on your own food.</span></div><button onClick={openAddFood}><Plus size={14}/>Add food</button></div>:null}
    <div className="overview-grid"><section className="panel food-panel"><div className="section-heading"><div><span className="eyebrow">IN YOUR KITCHEN</span><h2>The fridge, at a glance</h2></div><button className="text-button" onClick={()=>openPage('My food')}>All {foods.length} items <ArrowRight size={14}/></button></div><div className="food-summary"><div><strong>{foods.length}</strong><span>things on hand</span></div><div><strong className="amber-text">{priorityFoods.length}</strong><span>to use soon</span></div><div><strong className="green-text">₹{saved}</strong><span>value in fresh food</span></div></div><div className="food-list">{priorityFoods.slice(0,4).map(f=><FoodRow key={f.id} f={f} onDone={()=>finish(f)}/>)}{priorityFoods.length===0&&<Empty title="All caught up" body="Your food is looking fresh."/>}</div><button className="full-link" onClick={()=>openPage('My food')}>Open your food list <ArrowRight size={14}/></button></section>
     <section className="panel plan-panel"><div className="section-heading"><div><span className="eyebrow">{foods.length?'BASED ON YOUR FOOD':'A GOOD PLACE TO START'}</span><h2>{foods.length?'Next to check':'Start with your kitchen'}</h2></div>{foods.length>0&&<span className="date-chip">{Math.min(3,foods.length)} {foods.length===1?'item':'items'}</span>}</div>{foods.length===0?<div className="plan-empty"><p>Your list is empty, so there’s nothing to recommend yet.</p><button className="text-button" onClick={openAddFood}>Add your first food <ArrowRight size={14}/></button></div>:<div className="plan-list">{byDays.slice(0,3).map((food,index)=><button className="plan-row" key={food.id} onClick={()=>openPage('My food')}><span className="plan-number">{String(index+1).padStart(2,'0')}</span><span className="plan-copy"><b>{food.useByPassed?`${food.name} is past its use-by date`:food.state==='urgent'?`Check ${food.name} today`:food.state==='soon'?`Plan to use ${food.name}`:`Keep ${food.name} in view`}</b><small>{food.qty} {food.unit} · {food.useByPassed?'check the package date':daysLeft(food.days)}</small></span><ArrowRight size={15}/></button>)}</div>}{foods.length>0&&<div className="gentle-note"><Sparkles size={14}/><span>These reminders use items in your household inventory. Freshness dates are estimates; check food before use.</span></div>}</section>
    </div>
    {foods.length>0&&<div className="lower-grid"><section className="impact-strip"><div className="impact-leaf"><Leaf size={21}/></div><div><span className="eyebrow">RECORDED INVENTORY</span><h2>A clear picture of what’s on hand.</h2><p>About ₹{saved} in tracked items with an active freshness estimate. This is inventory value, not verified savings.</p></div><button className="text-button" onClick={()=>openPage('Your impact')}>Your impact <ArrowRight size={15}/></button></section><section className="panel mini-insight"><div className="eyebrow">FROM YOUR CURRENT LIST</div><p>{priorityFoods.length>0?`${priorityFoods[0].name} is first in your freshness estimates. Check its packaging and condition before deciding when to use it.`:'Nothing is near its freshness estimate right now. Keep logging what you have for useful kitchen reminders.'}</p><button className="text-button" onClick={()=>openPage('My food')}>Review your food <ArrowRight size={14}/></button></section></div>}
   </>}
  </div></main>
  {dialog&&<div className="modal-backdrop" onMouseDown={e=>e.target===e.currentTarget&&setDialog(false)}><form className="modal" role="dialog" aria-modal="true" aria-label="Add food" onSubmit={e=>{e.preventDefault();void addFood()}}><div className="modal-head"><div><span className="eyebrow">ADD TO YOUR KITCHEN</span><h2>What came home?</h2></div><button type="button" className="icon-button" onClick={()=>setDialog(false)} aria-label="Close"><X size={18}/></button></div><label>Food name<input autoFocus value={newName} onChange={e=>setNewName(e.target.value)} placeholder="e.g. Sweet potatoes" required maxLength={120}/></label><label>Quantity<input type="text" inputMode="decimal" value={newQty} onChange={e=>setNewQty(e.target.value)} placeholder="e.g. 2 or 500 g" required/></label><div className="auto-fill-summary"><b>We’ll fill in the rest</b><span>{suggestedFood.category} · {suggestedFood.subcategory} · {suggestedFood.dietary_type==='unspecified'?'Type to be confirmed':suggestedFood.dietary_type==='non_veg'?'Non-vegetarian':suggestedFood.dietary_type==='egg'?'Egg':'Vegetarian'}</span><span>Stored in {suggestedFood.location} · unit {parsedQuantity?.unit||suggestedFood.unit} · freshness estimate from food group</span></div><p className="form-hint"><TriangleAlert size={14}/>Suggestions use the food name and are editable after adding. Check package dates and the food itself.</p><div className="modal-footer"><button type="button" className="cancel-button" onClick={()=>setDialog(false)}>Cancel</button><button className="add-button" type="submit" disabled={adding||!newName.trim()||!parsedQuantity}><Plus size={16}/>Add food</button></div></form></div>}
  {showExitPrompt&&<div className="modal-backdrop exit-prompt-backdrop"><section className="modal exit-prompt" role="dialog" aria-modal="true" aria-labelledby="exit-prompt-title"><div className="modal-head"><div><span className="eyebrow">LEAVING KITCHLOOP</span><h2 id="exit-prompt-title">Sign out before you leave?</h2></div><button type="button" className="icon-button" onClick={()=>setShowExitPrompt(false)} aria-label="Stay signed in"><X size={18}/></button></div><p className="exit-prompt-copy">If you sign out, this browser will ask you to choose an account the next time you open Kitchloop.</p><div className="modal-footer"><button className="cancel-button" onClick={()=>setShowExitPrompt(false)}>Stay signed in</button><button className="add-button" onClick={signOutAndExit}><LogOut size={15}/>Sign out and exit</button></div></section></div>}
  {notice&&<div role="status" className="toast"><Check size={16}/>{notice}<button onClick={()=>setNotice('')} aria-label="Dismiss"><X size={14}/></button></div>}
  {apiToken&&profileId!==null&&<ProductTour userId={profileId} restartKey={tourStartRequest} paused={showExitPrompt} onNavigate={navigateTourPage}/>}
 </div>
}
function FoodRow({f,onDone}:{f:Food;onDone:()=>void}){return <div className="food-row"><div className="food-name-cell"><span className={`food-thumb ${f.subcategory.toLowerCase().replace(/\s/g,'-')}`}><FoodGlyph category={f.subcategory}/></span><span className="food-name"><b>{f.name}</b></span></div><span className="food-qty">{f.qty} {f.unit}</span><span className="food-place">{f.place}</span><span className="freshness"><i className={f.state}/><span><b>{f.useByPassed?'Use-by date passed':f.state==='urgent'?'Use or check today':f.state==='soon'?`${f.days} days, approx.`:'Fresh for now'}</b><small>{f.useByPassed?'Check the package date':f.state==='urgent'?'Estimated freshness window is ending':`Added ${f.bought}`}</small></span></span><button className="done-button" onClick={onDone}><Check size={14}/><span>Finished</span></button></div>}
function FoodGlyph({category}:{category:string}){return <span className="glyph-letter">{category==='Vegetables'?'V':category==='Fruit'?'F':category==='Dairy'?'D':category==='Leftovers'?'L':category==='Herbs'?'H':'·'}</span>}
function PageHead({kicker,title,sub,action}:{kicker:string;title:string;sub:string;action?:ReactNode}){return <div className="page-head"><div><div className="eyebrow">{kicker}</div><h1>{title}</h1><p className="subtitle">{sub}</p></div>{action}</div>}
function Empty({title,body}:{title:string;body:string}){return <div className="empty-state"><span><Apple size={19}/></span><b>{title}</b><p>{body}</p></div>}
function RecipeCards({foods,onOpen}:{foods:Food[];onOpen:()=>void}){return <div className="recipe-grid">{recipes.map((r,i)=>{const available=r.uses.filter(n=>foods.some(f=>!f.useByPassed&&ingredientKey(f.name)===ingredientKey(n)));const missing=r.uses.filter(n=>!available.includes(n));const priority=available.some(n=>foods.some(f=>!f.useByPassed&&ingredientKey(f.name)===ingredientKey(n)&&f.state==='urgent'));return <article className="recipe-card" key={r.name}><div className={`recipe-art art-${i}`}><span className="recipe-art-mark">{['◌','⌁','◒','○'][i]}</span><span className="recipe-time"><Clock3 size={12}/>{r.time}</span>{priority&&<span className="use-first">USES FOOD DUE SOON</span>}</div><div className="recipe-card-copy"><div className="recipe-tags">{r.tags.map(t=><span key={t}>{t}</span>)}</div><h3>{r.name}</h3><p>{r.about}</p><div className="recipe-ingredients"><span className="eyebrow">IN YOUR KITCHEN</span><div>{available.map(n=><span className="ingredient have" key={n}><Check size={11}/>{n}</span>)}{missing.map(n=><span className="ingredient missing" key={n}>+ {n}</span>)}</div></div><button className="text-button recipe-action" onClick={onOpen}>See how to make it <ArrowRight size={14}/></button></div></article>})}</div>}
export default App;
