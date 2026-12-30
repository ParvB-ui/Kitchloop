import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Plus, ScanLine } from 'lucide-react';
import DishTile, { inWords } from './DishTile';
import FoodPhoto, { DishPhoto } from './FoodPhoto';
import TimeLeft from './TimeLeft';
import RunningLow from './RunningLow';
import { fetchAdvice, type Advice } from './advice';
import { timeLeft, type Food } from './food';
import { cookingKey } from './foodInference';
import type { Recipe } from './RecipeDiscovery';
import type { TourPage } from './ProductTour';

const CARDS = 7;
const same = (a: string, b: string) => cookingKey(a) === cookingKey(b);
const placeOf = (food: Food) => food.place.split(' · ')[0];

type Props = {
  token: string; foods: Food[]; recipes: Recipe[]; recipeError: string;
  onPage: (page: TourPage) => void; onFood: (query: string) => void; onRecipe: (name: string) => void;
  onAdd: () => void; onUsed: (food: Food) => void; onBought: (item: Advice) => Promise<void>;
  onList: (name: string, quantity: number, unit: string) => Promise<boolean>; onNotice: (message: string) => void;
};
export default function HomePage({ token, foods, recipes, recipeError, onPage, onFood, onRecipe, onAdd, onUsed, onBought, onList, onNotice }: Props) {
  const soonest = useMemo(() => [...foods].sort((a, b) => a.days - b.days), [foods]);
  // Recipes arrive with those that use up food soonest first.
  const tonight = recipes.find(recipe => recipe.available.length && !recipe.missing.length) ?? recipes.find(recipe => recipe.available.length);
  const others = recipes.filter(recipe => recipe !== tonight && recipe.available.length);
  // Name a food only when it has two dishes to offer, so the row is never half empty.
  const nextFood = soonest.find(food => !tonight?.ingredients.some(name => same(name, food.name)) && others.filter(recipe => recipe.available.some(name => same(name, food.name))).length > 1);
  const nextDishes = (nextFood ? others.filter(recipe => recipe.available.some(name => same(name, nextFood.name))) : others).slice(0, 2);

  if (!foods.length) return <div className="home"><section className="first-food" data-tour="overview">
    <h1>What’s in your kitchen?</h1>
    <p>Add a few foods and Kitchloop will show what to use first and what you can cook with it.</p>
    <div><button className="add-button" onClick={onAdd}><Plus size={20} aria-hidden="true"/>Add your first food</button><button className="soft-button" data-tour="scan-home" onClick={() => onPage('Receipt scan')}><ScanLine size={20} aria-hidden="true"/>Scan a receipt</button></div>
  </section></div>;

  return <div className="home">
    {tonight && <section className="tonight" aria-label="Cook this next">
      <DishPhoto name={tonight.name} eager/>
      <div><div><h2>{tonight.name}</h2><p>{tonight.time_minutes} minutes{tonight.missing.length ? `. You need ${inWords(tonight.missing)}.` : ', and you have everything'}</p></div>
        <ul>{tonight.ingredients.map(name => <TonightFood key={name} name={name} food={soonest.find(food => !food.useByPassed && same(food.name, name))}/>)}</ul>
        <button onClick={() => onRecipe(tonight.name)}>See the recipe</button></div>
    </section>}
    {recipeError && <p className="module-error" role="alert">{recipeError}</p>}
    <FoodShelf foods={soonest} onAll={() => onPage('My food')} onFood={onFood} onUsed={onUsed}/>
    <RunningLow token={token} refresh={foods} onAdd={onList} onNotice={onNotice}/>
    {nextDishes.length > 0 && <section><div className="home-heading"><div><h2>{nextFood ? `Dishes for your ${nextFood.name.toLowerCase()}` : 'More with what you have'}</h2>{nextFood && <p>{nextFood.qty} {nextFood.unit}, {timeLeft(nextFood).text.toLowerCase()}</p>}</div><button className="text-button" onClick={() => onPage('Recipes')}>All recipes <ArrowRight size={18} aria-hidden="true"/></button></div>
      <div className="dishes">{nextDishes.map(recipe => <DishTile key={recipe.name} recipe={recipe} onOpen={onRecipe}/>)}</div></section>}
    <Usuals token={token} foods={foods} onBought={onBought} onScan={() => onPage('Receipt scan')}/>
  </div>;
}

function TonightFood({ name, food }: { name: string; food?: Food }) {
  if (!food) return <li><FoodPhoto name={name} group=""/><b>{name}</b><span>To buy</span></li>;
  return <li><FoodPhoto name={food.name} group={food.subcategory}/><b>{food.name}</b>{food.days <= 1 ? <strong>{timeLeft(food).text}</strong> : <span>{food.qty} {food.unit}</span>}</li>;
}

function FoodShelf({ foods, onAll, onFood, onUsed }: { foods: Food[]; onAll: () => void } & Pick<Props, 'onFood' | 'onUsed'>) {
  const [chosen, setChosen] = useState('All');
  const places = [...new Set(foods.map(placeOf))].sort();
  // Finishing the last food in a place removes its button, so fall back to everything.
  const place = places.includes(chosen) ? chosen : 'All';
  const here = place === 'All' ? foods : foods.filter(food => placeOf(food) === place);
  const dueBy = (days: number) => foods.filter(food => food.days <= days && !food.useByPassed).length;
  const count = dueBy(0) || dueBy(1);
  const title = count ? `${count} ${count === 1 ? 'food' : 'foods'} to use ${dueBy(0) ? 'today' : 'by tomorrow'}` : 'Nothing needs using yet';
  const shown = here.slice(0, CARDS);
  const now = shown.filter(food => food.days <= 1), later = shown.filter(food => food.days > 1);
  const card = (food: Food) => <FoodCard key={food.id} food={food} onFood={onFood} onUsed={onUsed}/>;
  return <section><div className="home-heading" data-tour="overview"><h1>{title}</h1>
    <div className="places" role="group" aria-label="Where it is kept">{['All', ...places].map(name => <button key={name} aria-pressed={place === name} onClick={() => setChosen(name)}>{name} {name === 'All' ? foods.length : foods.filter(food => placeOf(food) === name).length}</button>)}</div></div>
    <div className="shelf">{now.length > 0 && <div className="shelf-now">{now.map(card)}</div>}{later.length > 0 && <div className="shelf-later">{later.map(card)}</div>}</div>
    <div className="shelf-foot"><p>Dates are estimates. Check food before you eat it.</p>{here.length > CARDS && <button className="text-button" onClick={onAll}>See all {foods.length} foods <ArrowRight size={18} aria-hidden="true"/></button>}</div>
  </section>;
}

function FoodCard({ food, onFood, onUsed }: { food: Food } & Pick<Props, 'onFood' | 'onUsed'>) {
  return <article className="food-card"><div className="food-card-photo"><FoodPhoto name={food.name} group={food.subcategory}/>{food.useByPassed ? <button onClick={() => onFood(food.name)} aria-label={`Check ${food.name}`}>Check</button> : <button onClick={() => onUsed(food)} aria-label={`Mark ${food.name} as used up`}>Used up</button>}</div>
    <h3>{food.name}</h3><p>{food.qty} {food.unit}</p><TimeLeft food={food}/></article>;
}

function Usuals({ token, foods, onBought, onScan }: { onScan: () => void } & Pick<Props, 'token' | 'foods' | 'onBought'>) {
  const [items, setItems] = useState<Advice[]>([]);
  const [busy, setBusy] = useState('');
  // A shortcut only: if it cannot load, scanning a receipt still works.
  useEffect(() => { let live = true; fetchAdvice(token).then(found => { if (live) setItems(found); }).catch(() => {}); return () => { live = false; }; }, [token, foods]);
  const usual = [...items].sort((a, b) => b.times_finished - a.times_finished).slice(0, 6);
  async function add(item: Advice) { setBusy(item.name); try { await onBought(item); } finally { setBusy(''); } }
  return <section><div className="home-heading"><div><h2>{usual.length ? 'Add your usual shopping' : 'Been shopping?'}</h2><p>{usual.length ? 'Tap what you bought, or scan the whole receipt' : 'Scan the receipt to add everything at once'}</p></div><button className="soft-button" data-tour="scan-home" onClick={onScan}><ScanLine size={20} aria-hidden="true"/>Scan a receipt</button></div>
    {usual.length > 0 && <div className="usuals">{usual.map(item => <button key={`${item.name}-${item.unit}`} disabled={Boolean(busy)} onClick={() => void add(item)} aria-label={`Add ${item.typical_quantity} ${item.unit} of ${item.name} to your kitchen`}><FoodPhoto name={item.name} group={item.subcategory}/><span><b>{item.name}</b><small>{item.typical_quantity} {item.unit}</small></span><Plus size={20} aria-hidden="true"/></button>)}</div>}
  </section>;
}
