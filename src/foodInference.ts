export const foodTaxonomy: Record<string, string[]> = {
  'Produce': ['Vegetables', 'Fruit', 'Herbs'],
  'Dairy & eggs': ['Dairy', 'Eggs'],
  'Meat & seafood': ['Poultry', 'Meat', 'Seafood'],
  'Pantry': ['Rice & grains', 'Pulses & lentils', 'Spices', 'Oils & condiments', 'Canned & packaged'],
  'Bakery & frozen': ['Bakery', 'Frozen vegetables', 'Frozen meals'],
  'Leftovers': ['Leftovers'],
  'Other': ['Other'],
};

export type FoodDetails = { category: string; subcategory: string; dietary_type: 'veg'|'non_veg'|'egg'|'unspecified'; location: string; unit: string };

// The first match wins, so names that contain another food ("peanut butter", "tomato sauce") come first.
const rules: Array<{ terms: string[]; category: string; subcategory: string; diet?: FoodDetails['dietary_type']; location?: string; unit?: string }> = [
  { terms: ['fish sauce','oyster sauce'], category: 'Pantry', subcategory: 'Oils & condiments', diet: 'non_veg', location: 'Pantry', unit: 'pack' },
  { terms: ['peanut butter','almond butter','sauce','ketchup','vinegar','condiment','jam','pickle'], category: 'Pantry', subcategory: 'Oils & condiments', location: 'Pantry', unit: 'pack' },
  { terms: ['oil','ghee'], category: 'Pantry', subcategory: 'Oils & condiments', diet: 'veg', location: 'Pantry', unit: 'L' },
  { terms: ['coconut milk','almond milk','soy milk','oat milk','canned','tinned','juice'], category: 'Pantry', subcategory: 'Canned & packaged', location: 'Pantry', unit: 'pack' },
  { terms: ['ice cream'], category: 'Bakery & frozen', subcategory: 'Frozen meals', location: 'Freezer', unit: 'pack' },
  { terms: ['black pepper','white pepper','pepper powder','garlic powder','onion powder','ginger powder'], category: 'Pantry', subcategory: 'Spices', diet: 'veg', location: 'Pantry' },
  { terms: ['chicken','turkey','poultry'], category: 'Meat & seafood', subcategory: 'Poultry', diet: 'non_veg', location: 'Fridge' },
  { terms: ['fish','salmon','tuna','prawn','shrimp','seafood'], category: 'Meat & seafood', subcategory: 'Seafood', diet: 'non_veg', location: 'Fridge' },
  { terms: ['mutton','lamb','beef','pork','meat','bacon','sausage'], category: 'Meat & seafood', subcategory: 'Meat', diet: 'non_veg', location: 'Fridge' },
  { terms: ['egg','eggs'], category: 'Dairy & eggs', subcategory: 'Eggs', diet: 'egg', location: 'Fridge' },
  { terms: ['milk','buttermilk'], category: 'Dairy & eggs', subcategory: 'Dairy', diet: 'veg', location: 'Fridge', unit: 'L' },
  { terms: ['curd','yogurt','yoghurt','paneer','cheese','butter','cream'], category: 'Dairy & eggs', subcategory: 'Dairy', diet: 'veg', location: 'Fridge', unit: 'pack' },
  { terms: ['coriander powder','turmeric','cumin','chilli powder','chili powder','masala','spice','spices','peppercorn','cinnamon'], category: 'Pantry', subcategory: 'Spices', diet: 'veg', location: 'Pantry' },
  { terms: ['coriander','mint','parsley','basil','herb'], category: 'Produce', subcategory: 'Herbs', diet: 'veg', location: 'Fridge', unit: 'bunch' },
  { terms: ['banana','apple','mango','orange','grape','grapes','fruit','pear','berries','lemon'], category: 'Produce', subcategory: 'Fruit', diet: 'veg', location: 'Fridge' },
  { terms: ['frozen peas','frozen vegetables'], category: 'Bakery & frozen', subcategory: 'Frozen vegetables', diet: 'veg', location: 'Freezer' },
  { terms: ['spinach','tomato','tomatoes','potato','potatoes','onion','carrot','broccoli','cabbage','pepper','cucumber','vegetable','garlic','ginger','peas'], category: 'Produce', subcategory: 'Vegetables', diet: 'veg', location: 'Fridge' },
  { terms: ['rice','flour','atta','oats','wheat','quinoa','pasta'], category: 'Pantry', subcategory: 'Rice & grains', diet: 'veg', location: 'Pantry', unit: 'kg' },
  { terms: ['dal','lentil','lentils','chickpea','chickpeas','beans','pulses'], category: 'Pantry', subcategory: 'Pulses & lentils', diet: 'veg', location: 'Pantry', unit: 'kg' },
  { terms: ['bread','bun','loaf','bakery','toast'], category: 'Bakery & frozen', subcategory: 'Bakery', diet: 'veg', location: 'Counter' },
  { terms: ['frozen'], category: 'Bakery & frozen', subcategory: 'Frozen vegetables', diet: 'veg', location: 'Freezer' },
  { terms: ['leftover'], category: 'Leftovers', subcategory: 'Leftovers', location: 'Fridge' },
];

function singular(word: string): string {
  if (word.length < 4 || /(ss|us)$/.test(word)) return word;
  if (word.endsWith('ies')) return `${word.slice(0, -3)}y`;
  if (/(oes|ses|xes|ches|shes)$/.test(word)) return word.slice(0, -2);
  return word.endsWith('s') ? word.slice(0, -1) : word;
}

/** Compare food names without caring about case, punctuation, or plurals. Mirrors ingredient_key in the API. */
export function ingredientKey(name: string): string {
  return (name.toLowerCase().match(/[\p{L}\p{N}\p{M}_]+/gu) ?? []).map(singular).join(' ');
}

/** Different names for a food that cook the same way. Keep in step with COOKS_AS in the API. */
const cooksAs: Record<string, string[]> = {
  'milk': ['whole milk', 'toned milk', 'skimmed milk', 'semi skimmed milk', 'full cream milk', 'fresh milk'],
  'curd': ['yogurt', 'yoghurt', 'plain yogurt', 'natural yogurt', 'greek yogurt', 'dahi'],
  'onion': ['red onion', 'white onion', 'brown onion', 'yellow onion'],
  'potato': ['baby potato', 'new potato'],
  'tomato': ['cherry tomato', 'plum tomato', 'vine tomato'],
  'spinach': ['baby spinach', 'palak'],
  'coriander': ['cilantro', 'fresh coriander', 'coriander leaves', 'coriander leaf'],
  'pea': ['green pea', 'frozen pea', 'garden pea'],
  'bread': ['sourdough bread', 'sourdough', 'white bread', 'brown bread', 'wholemeal bread', 'whole wheat bread', 'sliced bread'],
  'rice': ['basmati rice', 'white rice', 'long grain rice', 'jasmine rice'],
  'flour': ['plain flour', 'all purpose flour', 'wheat flour', 'maida'],
  'oat': ['rolled oat', 'porridge oat'],
  'cheese': ['cheddar', 'cheddar cheese', 'mozzarella'],
  'pasta': ['spaghetti', 'penne', 'fusilli'],
  'chicken breast': ['chicken', 'chicken breast fillet', 'boneless chicken'],
  'fish': ['salmon', 'salmon fillet', 'fish fillet', 'cod', 'cod fillet', 'white fish'],
  'chickpea': ['canned chickpea', 'cooked chickpea', 'tinned chickpea'],
  'egg': ['free range egg'],
};
const cookingNames = new Map(Object.entries(cooksAs).flatMap(([food, others]) => others.map(other => [other, food] as const)));

/** Whether a food in the kitchen will do for this ingredient: "Milk" is fine for "Whole milk". */
export function cookingKey(name: string): string {
  const key = ingredientKey(name);
  return cookingNames.get(key) ?? key;
}

export function inferFoodDetails(name: string): FoodDetails {
  const padded = ` ${ingredientKey(name)} `;
  const matches = (term: string) => padded.includes(` ${ingredientKey(term)} `);
  const rule = rules.find(candidate => candidate.terms.some(matches));
  // "Frozen chicken" is still chicken, but it is kept in the freezer.
  const location = matches('frozen') ? 'Freezer' : rule?.location ?? 'Pantry';
  return rule
    ? { category: rule.category, subcategory: rule.subcategory, dietary_type: rule.diet ?? 'unspecified', location, unit: rule.unit ?? 'pieces' }
    : { category: 'Other', subcategory: 'Other', dietary_type: 'unspecified', location: 'Pantry', unit: 'pieces' };
}

const unitNames: Record<string, string> = { kg: 'kg', kgs: 'kg', g: 'g', gm: 'g', gms: 'g', gram: 'g', grams: 'g', ml: 'ml', l: 'L', litre: 'L', liter: 'L', litres: 'L', liters: 'L', piece: 'pieces', pieces: 'pieces', pc: 'pieces', pcs: 'pieces', bunch: 'bunch', bunches: 'bunch', pack: 'pack', packs: 'pack' };

export function normalizeUnit(unit: string): string {
  return unitNames[unit.trim().toLowerCase()] ?? unit.trim();
}

export function parseQuantity(input: string, fallbackUnit = 'pieces') {
  const match = input.trim().match(/^(\d+(?:[.,]\d+)?|[.,]\d+)\s*([a-z]+)?$/i);
  if (!match || (match[2] && !unitNames[match[2].toLowerCase()])) return null;
  const quantity = Number(match[1].replace(',', '.'));
  return Number.isFinite(quantity) && quantity > 0 ? { quantity, unit: match[2] ? normalizeUnit(match[2]) : fallbackUnit } : null;
}
