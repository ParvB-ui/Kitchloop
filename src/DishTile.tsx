import { DishPhoto } from './FoodPhoto';
import type { Recipe } from './RecipeDiscovery';

export const inWords = (names: string[]) => new Intl.ListFormat('en', { type: 'conjunction' }).format(names.map(name => name.toLowerCase()));

export default function DishTile({ recipe, onOpen, useUp = false }: { recipe: Recipe; onOpen: (name: string) => void; useUp?: boolean }) {
  return <button className="dish-tile" onClick={() => onOpen(recipe.name)}><DishPhoto name={recipe.name}/>
    <span><b>{recipe.name}</b><small>{recipe.missing.length ? `Needs ${inWords(recipe.missing)}` : 'You have everything'}</small>{useUp && recipe.uses_first.length > 0 && <small className="use-up">Uses up {inWords(recipe.uses_first)}</small>}</span>
    <strong>{recipe.time_minutes} min</strong></button>;
}
