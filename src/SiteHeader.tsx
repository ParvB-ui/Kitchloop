import { useMemo, useRef, useState } from 'react';
import type { FocusEvent, FormEvent, KeyboardEvent, ReactNode } from 'react';
import { ChevronDown, CookingPot, Home, LogOut, Menu, Plus, Refrigerator, Search, ShoppingBasket } from 'lucide-react';
import FoodPhoto, { DishPhoto } from './FoodPhoto';
import { timeLeft, type Food } from './food';
import type { Recipe } from './RecipeDiscovery';
import type { TourPage } from './ProductTour';

const mainPages: { page: TourPage; label: string; icon: typeof Home }[] = [
  { page: 'Overview', label: 'Home', icon: Home },
  { page: 'My food', label: 'My food', icon: Refrigerator },
  { page: 'Recipes', label: 'Recipes', icon: CookingPot },
  { page: 'Shopping list', label: 'Shopping', icon: ShoppingBasket },
];
const morePages: TourPage[] = ['Eat first', 'Receipt scan', 'Waste insights', 'Your impact', 'Household'];
export const allPages: TourPage[] = [...mainPages.map(entry => entry.page), ...morePages];

/** Close a popover when focus moves outside it or Escape is pressed. */
function closeWhenLeft(close: () => void) {
  return {
    onBlur: (event: FocusEvent<HTMLElement>) => { if (!event.currentTarget.contains(event.relatedTarget)) close(); },
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => { if (event.key === 'Escape') close(); },
  };
}

type Props = {
  page: TourPage; foods: Food[]; recipes: Recipe[]; person: string; household: string; tools: ReactNode;
  onPage: (page: TourPage) => void; onFood: (query: string) => void; onRecipe: (name: string) => void;
  onAdd: () => void; onGuide: () => void; onSignOut: () => void;
};
export default function SiteHeader({ page, foods, recipes, person, household, tools, onPage, onFood, onRecipe, onAdd, onGuide, onSignOut }: Props) {
  const [moreOpen, setMoreOpen] = useState(false);
  const moreButton = useRef<HTMLButtonElement>(null);
  const choose = (action: () => void) => () => { setMoreOpen(false); action(); };
  return <header className="site-header"><div className="site-header-inner">
    <button className="brand" onClick={() => onPage('Overview')} aria-label="Kitchloop home">kitchloop</button>
    <nav aria-label="Main">{mainPages.map(({ page: target, label, icon: Icon }) => <button key={target} className={page === target ? 'active' : ''} aria-current={page === target ? 'page' : undefined} onClick={() => onPage(target)}><Icon size={22} strokeWidth={1.9} aria-hidden="true"/>{label}</button>)}</nav>
    <div className="more-menu" {...closeWhenLeft(() => setMoreOpen(false))} onKeyDown={event => { if (event.key === 'Escape' && moreOpen) { setMoreOpen(false); moreButton.current?.focus(); } }}>
      <button ref={moreButton} className={morePages.includes(page) ? 'active' : ''} aria-label="More" aria-expanded={moreOpen} onClick={() => setMoreOpen(open => !open)}><span>More</span><ChevronDown size={16} aria-hidden="true"/><Menu size={22} aria-hidden="true"/></button>
      {moreOpen && <div className="popover more-panel" tabIndex={-1}>
        <p><b>{person || 'Home cook'}</b><span>{household || 'My household'}</span></p>
        {morePages.map(target => <button key={target} aria-current={page === target ? 'page' : undefined} onClick={choose(() => onPage(target))}>{target}</button>)}
        <hr/>
        <button onClick={choose(onGuide)}>Help and guide</button>
        <button onClick={choose(onSignOut)}><LogOut size={18} aria-hidden="true"/>Sign out</button>
      </div>}
    </div>
    <KitchenSearch foods={foods} recipes={recipes} onFood={onFood} onRecipe={onRecipe}/>
    <button data-tour="add-food" className="add-button header-add" onClick={onAdd}><Plus size={20} aria-hidden="true"/><span>Add food</span></button>
    <div className="header-tools">{tools}</div>
  </div></header>;
}

function KitchenSearch({ foods, recipes, onFood, onRecipe }: Pick<Props, 'foods' | 'recipes' | 'onFood' | 'onRecipe'>) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const text = query.trim().toLowerCase();
  const found = useMemo(() => text ? {
    foods: foods.filter(food => food.name.toLowerCase().includes(text)).slice(0, 5),
    recipes: recipes.filter(recipe => [recipe.name, ...recipe.ingredients].some(name => name.toLowerCase().includes(text))).slice(0, 3),
  } : { foods: [], recipes: [] }, [text, foods, recipes]);
  const finish = (action: () => void) => { setQuery(''); setOpen(false); action(); };
  function submit(event: FormEvent) {
    event.preventDefault();
    if (found.foods.length) finish(() => onFood(query.trim()));
    else if (found.recipes.length) finish(() => onRecipe(found.recipes[0].name));
  }
  return <form className="kitchen-search" role="search" onSubmit={submit} {...closeWhenLeft(() => setOpen(false))}>
    <label><Search size={20} aria-hidden="true"/><input type="search" aria-label="Search your food or a recipe" placeholder="Search your food or a recipe" value={query} onFocus={() => setOpen(true)} onChange={event => { setQuery(event.target.value); setOpen(true); }}/></label>
    {/* Keep focus in the search box while clicking, or the results would close first. */}
    {open && text && <div className="popover search-panel" onMouseDown={event => event.preventDefault()}>
      {found.foods.map(food => <button type="button" key={food.id} onClick={() => finish(() => onFood(food.name))}><FoodPhoto name={food.name} group={food.subcategory}/><span><b>{food.name}</b><small>{timeLeft(food).text}</small></span></button>)}
      {found.recipes.map(recipe => <button type="button" key={recipe.name} onClick={() => finish(() => onRecipe(recipe.name))}><DishPhoto name={recipe.name}/><span><b>{recipe.name}</b><small>Recipe, {recipe.time_minutes} minutes</small></span></button>)}
      {!found.foods.length && !found.recipes.length && <p>No food or recipe matches “{query.trim()}”.</p>}
    </div>}
  </form>;
}
