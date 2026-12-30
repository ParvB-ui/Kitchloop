import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { ArrowRight, Check, LogOut, Moon, Plus, Sun, TriangleAlert, X } from 'lucide-react';
import HouseholdSettings from './HouseholdSettings';
import ReceiptDesk from './ReceiptDesk';
import NotificationCenter from './NotificationCenter';
import WasteInsights from './WasteInsights';
import ShoppingAssistant from './ShoppingAssistant';
import InventoryWorkspace from './InventoryWorkspace';
import RecipeDiscovery, { fetchRecipes, type Recipe } from './RecipeDiscovery';
import DishTile from './DishTile';
import HomePage from './HomePage';
import SiteHeader, { allPages } from './SiteHeader';
import type { Advice } from './advice';
import welcomePhoto from './assets/food/toast.jpg';
import ProductTour, { type TourPage } from './ProductTour';
import { apiFetch, errorText, readJson, SESSION_EXPIRED } from './api';
import { fetchAllFoods, localToday, mapApiFood, type Food } from './food';
import { useEscape } from './useEscape';
import { inferFoodDetails, parseQuantity } from './foodInference';
const ImpactAnalytics=lazy(()=>import('./ImpactAnalytics'));

type Page=TourPage;
type AuthMode='login'|'register'|'forgot'|'reset';
type HistoryEntry={kitchloopPage?:Page}|null;
const TOKEN_KEY='kitchloop-token';
/** The code from a password reset email, taken out of the address so it is not left in the browser history. */
function takeResetCode():string{
 const code=window.location.hash.match(/^#reset=([\w.]+)$/)?.[1]??'';
 if(code)window.history.replaceState(window.history.state,'',window.location.pathname+window.location.search);
 return code;
}
const authText:Record<AuthMode,{title:string;sub:string;button:string}>={
 login:{title:'Use up the food you already have',sub:'See what to eat first, what you can cook with it, and how much to buy next time.',button:'Sign in'},
 register:{title:'Use up the food you already have',sub:'See what to eat first, what you can cook with it, and how much to buy next time.',button:'Create household'},
 forgot:{title:'Forgot your password?',sub:'Enter your email and we will send you a link to choose a new one.',button:'Email me a link'},
 reset:{title:'Choose a new password',sub:'Use at least 10 characters. You will be signed out on your other devices.',button:'Save new password'},
};
/** The page stored in the current browser-history entry, or null before the app's first entry. */
function historyPage():Page|null{
 const saved=(window.history.state as HistoryEntry)?.kitchloopPage;
 return allPages.find(name=>name===saved)??null;
}
function App(){
 const [resetCode,setResetCode]=useState(takeResetCode);
 // A reset link opens the new-password screen even if someone is signed in here.
 const [apiToken,setApiToken]=useState(()=>{if(resetCode)sessionStorage.removeItem(TOKEN_KEY);return sessionStorage.getItem(TOKEN_KEY)??'';});
 const [loadState,setLoadState]=useState<'loading'|'ready'|'failed'>('loading');
 const [loadError,setLoadError]=useState('');
 const [profileName,setProfileName]=useState('');
 const [profileId,setProfileId]=useState<number|string|null>(null);
 const [householdName,setHouseholdName]=useState('');
 const [foods,setFoods]=useState<Food[]>([]);
 const [page,setPage]=useState<Page>(()=>historyPage()??'Overview');
 const [tourStartRequest,setTourStartRequest]=useState(0);
 const [darkMode,setDarkMode]=useState(()=>localStorage.getItem('kitchloop-theme')==='dark');
 const [recipes,setRecipes]=useState<Recipe[]>([]);
 const [recipeError,setRecipeError]=useState('');
 const [foodQuery,setFoodQuery]=useState('');
 const [recipeName,setRecipeName]=useState('');
 const [dialog,setDialog]=useState(false);
 const [newName,setNewName]=useState('');
 const [newQty,setNewQty]=useState('');
 const [adding,setAdding]=useState(false);
 const [notice,setNotice]=useState('');
 const [undo,setUndo]=useState<(()=>void)|null>(null);
 const [showExitPrompt,setShowExitPrompt]=useState(false);
 const [authLoading,setAuthLoading]=useState(false);
 const [authError,setAuthError]=useState('');
 const [authMode,setAuthMode]=useState<AuthMode>(()=>resetCode?'reset':'login');
 const [authNotice,setAuthNotice]=useState('');
 const [authName,setAuthName]=useState('');
 const [email,setEmail]=useState('');
 const [password,setPassword]=useState('');
 const exitInProgress=useRef(false);
 const noticeTimer=useRef(0);
 const finishing=useRef(new Set<number>());
 const currentToken=useRef(apiToken);
 const currentPage=useRef(page);
 useEffect(()=>{currentToken.current=apiToken;currentPage.current=page;});

 // A message with an Undo button stays longer, so there is time to read it and reach the button.
 const flash=useCallback((message:string,onUndo?:()=>void)=>{
  window.clearTimeout(noticeTimer.current);
  setNotice(message);setUndo(()=>onUndo??null);
  noticeTimer.current=window.setTimeout(()=>setNotice(''),onUndo?15000:4000);
 },[]);

 const loadHousehold=useCallback(async(token:string)=>{
  const [response,items]=await Promise.all([apiFetch('/api/auth/me',{headers:{Authorization:`Bearer ${token}`}}),fetchAllFoods(token)]);
  const profile=await readJson(response);
  if(!response.ok)throw new Error(errorText(profile.detail,'Could not open your kitchen. Please try again.'));
  if(currentToken.current!==token)return;
  setHouseholdName(profile.household.name);setProfileName(profile.name);setProfileId(profile.id);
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
  setAuthError('');setAuthNotice('');setAuthLoading(true);
  try{
   const post=(url:string,body:object)=>apiFetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(!demo&&(authMode==='forgot'||authMode==='reset')){
    const response=authMode==='forgot'?await post('/api/auth/forgot-password',{email}):await post('/api/auth/reset-password',{token:resetCode,password});
    const body=await readJson(response);
    if(!response.ok)throw new Error(errorText(body.detail,'That did not work. Please try again.'));
    if(authMode==='reset'){setPassword('');setResetCode('');setAuthMode('login');}
    setAuthNotice(body.message);return;
   }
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
 useEffect(()=>{
  // Pasting a reset link into a tab that is already open only changes the part after the #.
  const onHash=()=>{if(window.location.hash.startsWith('#reset='))window.location.reload();};
  window.addEventListener('hashchange',onHash);
  return()=>window.removeEventListener('hashchange',onHash);
 },[]);
 const switchAuth=(mode:AuthMode)=>{setAuthMode(mode);setPassword('');setAuthError('');setAuthNotice('');};
 const signOut=useCallback(()=>{
  sessionStorage.removeItem(TOKEN_KEY);
  if(historyPage())window.history.replaceState({kitchloopPage:'Overview'},'');
  setApiToken('');setProfileName('');setProfileId(null);setFoods([]);setHouseholdName('');setPage('Overview');setDialog(false);setShowExitPrompt(false);setRecipes([]);setNotice('');setAuthMode('login');setEmail('');setPassword('');setAuthError('');setAuthNotice('');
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
  setFoodQuery('');setRecipeName('');
  if(historyPage()!==next)window.history.pushState({kitchloopPage:next},'');
  setPage(next);window.scrollTo(0,0);
 },[]);
 const openFood=(query:string)=>{openPage('My food');setFoodQuery(query);};
 const openRecipe=(name:string)=>{openPage('Recipes');setRecipeName(name);};
 const navigateTourPage=useCallback((next:Page)=>{window.history.replaceState({kitchloopPage:next},'');setPage(next);},[]);
 useEffect(()=>{
  if(!apiToken)return;
  exitInProgress.current=false;
  if(!historyPage())window.history.pushState({kitchloopPage:currentPage.current},'');
  const onPopState=()=>{
   if(exitInProgress.current)return;
   setDialog(false);
   const previous=historyPage();
   if(previous){setPage(previous);setShowExitPrompt(false);return;}
   window.history.pushState({kitchloopPage:currentPage.current},'');
   setShowExitPrompt(true);
  };
  window.addEventListener('popstate',onPopState);
  return()=>window.removeEventListener('popstate',onPopState);
 },[apiToken]);
 useEffect(()=>{
  if(!apiToken||loadState!=='ready')return;
  let live=true;
  fetchRecipes(apiToken).then(found=>{if(live){setRecipes(found);setRecipeError('');}}).catch(error=>{if(live)setRecipeError(error instanceof Error?error.message:'Recipes could not be loaded.');});
  return()=>{live=false;};
 },[apiToken,loadState,foods]);
 useEffect(()=>{document.documentElement.dataset.theme=darkMode?'dark':'light';document.querySelector('meta[name="theme-color"]')?.setAttribute('content',darkMode?'#131613':'#ffffff');localStorage.setItem('kitchloop-theme',darkMode?'dark':'light');},[darkMode]);
 useEscape(dialog,()=>setDialog(false));
 useEscape(showExitPrompt,()=>setShowExitPrompt(false));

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
 async function addUsual(usual:Advice){
  try{
   const {name,category,subcategory,dietary_type,location,unit}=usual;
   const response=await apiFetch('/api/inventory',{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${apiToken}`},body:JSON.stringify({name,category,subcategory,dietary_type,location,unit,quantity:usual.typical_quantity,price_inr:0,purchased_on:localToday()})});
   const data=await readJson(response);
   if(!response.ok)throw new Error(errorText(data.detail,'Could not add this food.'));
   setFoods(v=>[mapApiFood(data,'Today'),...v]);
   flash(`${usual.typical_quantity} ${unit} of ${name} added to your kitchen.`);
  }catch(error){flash(error instanceof Error?error.message:'Could not add this food.');}
 }
 async function addToList(name:string,quantity:number,unit:string){
  try{
   const response=await apiFetch('/api/shopping-list',{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${apiToken}`},body:JSON.stringify({name,quantity,unit})});
   if(!response.ok)throw new Error(errorText((await readJson(response)).detail,'Could not add that to your list.'));
   flash(`${quantity} ${unit} of ${name} added to your shopping list.`);return true;
  }catch(error){flash(error instanceof Error?error.message:'Could not add that to your list.');return false;}
 }
 async function finish(f:Food){
  if(finishing.current.has(f.id))return;
  finishing.current.add(f.id);
  try{
   const response=await apiFetch(`/api/inventory/${f.id}/consume`,{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${apiToken}`},body:JSON.stringify({quantity:f.qty,note:'Recorded from Kitchloop'})});
   const data=await readJson(response);
   if(!response.ok)throw new Error(errorText(data.detail,'Could not record this food outcome.'));
   setFoods(v=>data.remaining<=0?v.filter(x=>x.id!==f.id):v.map(x=>x.id===f.id?mapApiFood(data.item):x));
   flash(`${f.name} marked as used up.`);
  }catch(error){flash(error instanceof Error?error.message:'Could not record this food outcome.');}
  finally{finishing.current.delete(f.id);}
 }
 if(!apiToken)return <div className="auth-shell"><img className="auth-photo" src={welcomePhoto} alt="A fried egg and salad greens on toast"/><section className="auth-panel"><div className="auth-brand">kitchloop</div><h1>{authText[authMode].title}</h1><p className="subtitle">{authText[authMode].sub}</p><form onSubmit={e=>{e.preventDefault();void signIn()}}>{authMode==='register'&&<><label>Your name<input autoComplete="name" value={authName} onChange={e=>setAuthName(e.target.value)} required minLength={1} maxLength={100}/></label><label>Household name<input value={householdName} onChange={e=>setHouseholdName(e.target.value)} maxLength={100} placeholder="My household"/></label></>}{authMode!=='reset'&&<label>Email<input type="email" autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} required/></label>}{authMode!=='forgot'&&<label>{authMode==='reset'?'New password':'Password'}<input type="password" autoComplete={authMode==='login'?'current-password':'new-password'} value={password} onChange={e=>setPassword(e.target.value)} required minLength={authMode==='login'?1:10}/></label>}{authNotice&&<p className="auth-notice" role="status">{authNotice}</p>}{authError&&<p className="auth-error" role="alert">{authError}</p>}<button className="add-button auth-submit" disabled={authLoading}>{authLoading?'Connecting…':authText[authMode].button}</button></form>{authMode==='login'&&<button className="auth-switch" onClick={()=>switchAuth('forgot')}>Forgot your password?</button>}{authMode==='reset'&&<button className="auth-switch" onClick={()=>switchAuth('forgot')}>Get a new link</button>}<button className="auth-switch" onClick={()=>switchAuth(authMode==='login'?'register':'login')}>{authMode==='login'?'New to Kitchloop? Create an account':authMode==='register'?'Already have an account? Sign in':'Back to sign in'}</button>{import.meta.env.DEV&&<><div className="auth-divider"><span>or look around first</span></div><button className="demo-button" onClick={()=>void signIn(true)} disabled={authLoading}>Open the sample kitchen <ArrowRight size={15}/></button></>}<small className="auth-foot">Your kitchen stays private to your household. Freshness reminders are estimates, not food-safety advice.</small></section></div>;
 if(loadState!=='ready')return <div className="auth-shell auth-status"><section className="auth-panel"><div className="auth-brand">kitchloop</div>{loadState==='loading'?<p className="subtitle" role="status">Opening your kitchen…</p>:<><p className="auth-error" role="alert">{loadError}</p><button className="add-button auth-submit" onClick={()=>void openKitchen(apiToken)}>Try again</button><button className="auth-switch" onClick={signOut}>Sign out</button></>}</section></div>;
 return <div className="app-shell">
  <SiteHeader page={page} foods={foods} recipes={recipes} person={profileName} household={householdName} onPage={openPage} onFood={openFood} onRecipe={openRecipe} onAdd={openAddFood} onGuide={()=>setTourStartRequest(v=>v+1)} onSignOut={signOut} tools={<><button data-tour="appearance" className="icon-button" onClick={()=>setDarkMode(v=>!v)} aria-label={`Switch to ${darkMode?'light':'dark'} appearance`} title={`${darkMode?'Light':'Dark'} appearance`}>{darkMode?<Sun size={22}/>:<Moon size={22}/>}</button><span data-tour="notifications" className="notification-tour-anchor"><NotificationCenter token={apiToken} onShop={()=>openPage('Shopping list')}/></span></>}/>
  <main className="main">
  <div className="content">
   {page==='Recipes'&&<><PageHead title="Recipes" sub="Dishes for the food you have, starting with what needs using."/><div data-tour="recipes"><RecipeDiscovery key={recipeName} open={recipeName} token={apiToken} onNotice={flash} onCooked={refresh}/></div></>}
   {page==='My food'&&<><PageHead title="My food" sub="Sorted by what to use first."/><div data-tour="my-food"><InventoryWorkspace key={foodQuery} initialQuery={foodQuery} token={apiToken} foods={foods} onChange={setFoods} onAdd={openAddFood}/></div></>}
   {page==='Eat first'&&<><PageHead title="Eat first" sub="Food that will not keep much longer, and what to cook with it."/><div data-tour="eat-first"><InventoryWorkspace token={apiToken} foods={foods} onChange={setFoods} onAdd={openAddFood} priority/>{recipes.some(r=>r.uses_first.length)&&<section className="recipe-group"><h2>Dishes that use them up</h2><div className="dishes">{recipes.filter(r=>r.uses_first.length).slice(0,4).map(r=><DishTile key={r.name} recipe={r} onOpen={openRecipe} useUp/>)}</div></section>}</div></>}
   {page==='Shopping list'&&<><PageHead title="Shopping list" sub="Suggested amounts come from what your household finishes and throws away."/><div data-tour="shopping"><ShoppingAssistant token={apiToken} onInventoryChange={refresh} onNotice={flash}/></div></>}
   {page==='Waste insights'&&<><PageHead title="Waste insights" sub="Which foods you finish, and which end up in the bin."/><div data-tour="insights"><WasteInsights token={apiToken} onShop={()=>openPage('Shopping list')}/></div></>}
   {page==='Your impact'&&<><PageHead title="Your impact" sub="How much of your food gets eaten."/><div data-tour="impact"><Suspense fallback={<p className="blank" role="status">Loading your history…</p>}><ImpactAnalytics token={apiToken}/></Suspense></div></>}
   {page==='Receipt scan'&&<><PageHead title="Scan a receipt" sub="Add a whole shop at once from one photo."/><div data-tour="receipt"><ReceiptDesk token={apiToken} onDone={refresh}/></div></>}
   {page==='Household'&&<><PageHead title="Household" sub="The people who share this kitchen."/><div data-tour="household"><HouseholdSettings token={apiToken} name={householdName} onName={setHouseholdName} onJoined={refresh}/></div></>}
   {page==='Overview'&&<HomePage token={apiToken} foods={foods} recipes={recipes} recipeError={recipeError} onPage={openPage} onFood={openFood} onRecipe={openRecipe} onAdd={openAddFood} onUsed={food=>void finish(food)} onBought={addUsual} onList={addToList} onNotice={flash}/>}
  </div></main>
  {dialog&&<div className="modal-backdrop" onMouseDown={e=>e.target===e.currentTarget&&setDialog(false)}><form className="modal" role="dialog" aria-modal="true" aria-label="Add food" onSubmit={e=>{e.preventDefault();void addFood()}}><div className="modal-head"><div><h2>What came home?</h2></div><button type="button" className="icon-button" onClick={()=>setDialog(false)} aria-label="Close"><X size={18}/></button></div><label>Food name<input autoFocus value={newName} onChange={e=>setNewName(e.target.value)} placeholder="e.g. Sweet potatoes" required maxLength={120}/></label><label>Quantity<input type="text" inputMode="decimal" value={newQty} onChange={e=>setNewQty(e.target.value)} placeholder="e.g. 2 or 500 g" required/></label><div className="auto-fill-summary"><b>We’ll fill in the rest</b><span>{suggestedFood.category} · {suggestedFood.subcategory} · {suggestedFood.dietary_type==='unspecified'?'Type to be confirmed':suggestedFood.dietary_type==='non_veg'?'Non-vegetarian':suggestedFood.dietary_type==='egg'?'Egg':'Vegetarian'}</span><span>Stored in {suggestedFood.location} · unit {parsedQuantity?.unit||suggestedFood.unit} · freshness estimate from food group</span></div><p className="form-hint"><TriangleAlert size={14}/>Suggestions use the food name and are editable after adding. Check package dates and the food itself.</p><div className="modal-footer"><button type="button" className="cancel-button" onClick={()=>setDialog(false)}>Cancel</button><button className="add-button" type="submit" disabled={adding||!newName.trim()||!parsedQuantity}><Plus size={16}/>Add food</button></div></form></div>}
  {showExitPrompt&&<div className="modal-backdrop exit-prompt-backdrop"><section className="modal exit-prompt" role="dialog" aria-modal="true" aria-labelledby="exit-prompt-title"><div className="modal-head"><div><h2 id="exit-prompt-title">Sign out before you leave?</h2></div><button type="button" className="icon-button" onClick={()=>setShowExitPrompt(false)} aria-label="Stay signed in"><X size={18}/></button></div><p className="exit-prompt-copy">If you sign out, this browser will ask you to choose an account the next time you open Kitchloop.</p><div className="modal-footer"><button className="cancel-button" onClick={()=>setShowExitPrompt(false)}>Stay signed in</button><button className="add-button" onClick={signOutAndExit}><LogOut size={15}/>Sign out and exit</button></div></section></div>}
  {notice&&<div role="status" className="toast"><Check size={16}/>{notice}{undo&&<button className="toast-undo" onClick={()=>{setNotice('');undo();}}>Undo</button>}<button onClick={()=>setNotice('')} aria-label="Dismiss"><X size={14}/></button></div>}
  {apiToken&&profileId!==null&&<ProductTour userId={profileId} restartKey={tourStartRequest} paused={showExitPrompt} onNavigate={navigateTourPage}/>}
 </div>
}
function PageHead({title,sub}:{title:string;sub:string}){return <div className="page-head"><h1>{title}</h1><p className="subtitle">{sub}</p></div>}
export default App;
