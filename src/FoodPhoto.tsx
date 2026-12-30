import { Apple, Bean, Beef, Carrot, Croissant, Drumstick, Egg, Fish, Leaf, Milk, Package, Snowflake, Soup, Wheat } from 'lucide-react';
import { ingredientKey } from './foodInference';
const files = import.meta.glob<string>('./assets/food/*.jpg', { eager: true, import: 'default' });
const photo = (file: string) => files[`./assets/food/${file}.jpg`];

// The food group has to match too, so tomato sauce does not get a photo of fresh tomatoes.
const photos: [word: string, group: string, file: string][] = [
  ['spinach', 'Vegetables', 'spinach'], ['tomato', 'Vegetables', 'tomatoes'], ['potato', 'Vegetables', 'potatoes'],
  ['onion', 'Vegetables', 'onions'], ['carrot', 'Vegetables', 'carrots'], ['cucumber', 'Vegetables', 'cucumbers'],
  ['garlic', 'Vegetables', 'garlic'], ['pea', 'Vegetables', 'peas'], ['pea', 'Frozen vegetables', 'peas'],
  ['banana', 'Fruit', 'bananas'], ['apple', 'Fruit', 'apples'], ['orange', 'Fruit', 'oranges'], ['lemon', 'Fruit', 'lemons'],
  ['coriander', 'Herbs', 'coriander'], ['cilantro', 'Herbs', 'coriander'], ['turmeric', 'Spices', 'turmeric'],
  ['milk', 'Dairy', 'milk'], ['cheese', 'Dairy', 'cheese'], ['yogurt', 'Dairy', 'yogurt'], ['yoghurt', 'Dairy', 'yogurt'], ['curd', 'Dairy', 'yogurt'],
  ['egg', 'Eggs', 'eggs'], ['bread', 'Bakery', 'bread'], ['fish', 'Seafood', 'fish'], ['dal', 'Leftovers', 'dal'],
  ['rice', 'Rice & grains', 'rice'], ['oat', 'Rice & grains', 'oats'], ['pasta', 'Rice & grains', 'pasta'],
  ['chickpea', 'Pulses & lentils', 'chickpeas'], ['chickpea', 'Canned & packaged', 'chickpeas'],
];
// Words that make it a different food: rice flour, sweet potatoes, spring onions, fish fingers.
const somethingElse = new Set(['flour', 'noodle', 'cake', 'pie', 'finger', 'cracker', 'biscuit', 'crisp', 'pudding', 'soup', 'salad', 'sweet', 'spring']);
const groupIcons: Record<string, typeof Apple> = {
  Vegetables: Carrot, Fruit: Apple, Herbs: Leaf, Dairy: Milk, Eggs: Egg, Poultry: Drumstick, Meat: Beef, Seafood: Fish,
  Bakery: Croissant, 'Rice & grains': Wheat, 'Pulses & lentils': Bean, Leftovers: Soup, 'Frozen vegetables': Snowflake, 'Frozen meals': Snowflake,
};
// Green chutney toast has no photo of its own, so it shows its bread.
const dishes: Record<string, string> = {
  'Egg and greens toast': 'toast', 'Tomato dal': 'dal', 'Quick chicken and tomato skillet': 'chicken',
  'Spinach & paneer bhurji': 'spinach-paneer', 'Green chutney toast': 'bread', 'Banana lassi': 'banana-lassi',
  'Vegetable fried rice': 'fried-rice', 'Onion and tomato omelette': 'omelette', 'Apple porridge': 'apple-porridge',
  'Banana pancakes': 'banana-pancakes', 'French toast': 'french-toast', 'Grilled cheese sandwich': 'grilled-cheese',
  'Tomato soup': 'tomato-soup', 'Tomato pasta': 'tomato-pasta', 'Potato and pea curry': 'potato-curry',
  'Roast potatoes and carrots': 'roast-vegetables', 'Chicken curry': 'chicken-curry', 'Lemon baked fish': 'baked-fish',
  'Chickpea salad': 'chickpea-salad', 'Cucumber yogurt salad': 'cucumber-yogurt',
};

export function foodPhoto(name: string, group: string): string | undefined {
  // A cooked dish is saved to leftovers under its recipe name.
  if (group === 'Leftovers' && dishes[name]) return dishPhoto(name);
  const words = ingredientKey(name).split(' ');
  if (words.some(word => somethingElse.has(word))) return undefined;
  const match = photos.find(([word, foodGroup]) => foodGroup === group && words.includes(word));
  return match && photo(match[2]);
}

export function dishPhoto(name: string): string | undefined {
  return dishes[name] && photo(dishes[name]);
}

/** Decorative: the food name is always written next to it. */
export default function FoodPhoto({ name, group }: { name: string; group: string }) {
  const src = foodPhoto(name, group);
  const Icon = groupIcons[group] ?? Package;
  return <span className="food-photo">{src ? <img src={src} alt="" loading="lazy" decoding="async"/> : <Icon strokeWidth={1.5} aria-hidden="true"/>}</span>;
}

export function DishPhoto({ name, eager = false }: { name: string; eager?: boolean }) {
  const src = dishPhoto(name);
  return <span className="food-photo">{src ? <img src={src} alt="" loading={eager ? 'eager' : 'lazy'} decoding="async"/> : <Soup strokeWidth={1.5} aria-hidden="true"/>}</span>;
}
