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

const rules: Array<{ terms: string[]; category: string; subcategory: string; diet?: FoodDetails['dietary_type']; location?: string; unit?: string }> = [
  { terms: ['chicken','turkey','poultry'], category: 'Meat & seafood', subcategory: 'Poultry', diet: 'non_veg', location: 'Fridge' },
  { terms: ['fish','salmon','tuna','prawn','shrimp','seafood'], category: 'Meat & seafood', subcategory: 'Seafood', diet: 'non_veg', location: 'Fridge' },
  { terms: ['mutton','lamb','beef','pork','meat','bacon','sausage'], category: 'Meat & seafood', subcategory: 'Meat', diet: 'non_veg', location: 'Fridge' },
  { terms: ['egg','eggs'], category: 'Dairy & eggs', subcategory: 'Eggs', diet: 'egg', location: 'Fridge' },
  { terms: ['milk','curd','yogurt','yoghurt','paneer','cheese','butter','cream'], category: 'Dairy & eggs', subcategory: 'Dairy', diet: 'veg', location: 'Fridge', unit: 'L' },
  { terms: ['coriander powder','turmeric','cumin','chilli powder','chili powder','masala','spice','spices','peppercorn','cinnamon'], category: 'Pantry', subcategory: 'Spices', diet: 'veg', location: 'Pantry' },
  { terms: ['coriander','mint','parsley','basil','herb'], category: 'Produce', subcategory: 'Herbs', diet: 'veg', location: 'Fridge', unit: 'bunch' },
  { terms: ['banana','apple','mango','orange','grape','grapes','fruit','pear','berries','lemon'], category: 'Produce', subcategory: 'Fruit', diet: 'veg', location: 'Fridge' },
  { terms: ['spinach','tomato','tomatoes','potato','potatoes','onion','carrot','broccoli','cabbage','pepper','cucumber','vegetable','garlic','ginger'], category: 'Produce', subcategory: 'Vegetables', diet: 'veg', location: 'Fridge' },
  { terms: ['rice','flour','atta','oats','wheat','quinoa','pasta'], category: 'Pantry', subcategory: 'Rice & grains', diet: 'veg', location: 'Pantry', unit: 'kg' },
  { terms: ['dal','lentil','lentils','chickpea','chickpeas','beans','pulses'], category: 'Pantry', subcategory: 'Pulses & lentils', diet: 'veg', location: 'Pantry', unit: 'kg' },
  { terms: ['oil','vinegar','sauce','condiment','ghee'], category: 'Pantry', subcategory: 'Oils & condiments', diet: 'veg', location: 'Pantry', unit: 'L' },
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

export function inferFoodDetails(name: string): FoodDetails {
  const normalized = name.toLocaleLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ');
  const padded = ` ${normalized.trim()} `;
  const rule = rules.find(candidate => candidate.terms.some(term => padded.includes(` ${term} `) || (!term.endsWith('s') && padded.includes(` ${term}s `))));
  return rule
    ? { category: rule.category, subcategory: rule.subcategory, dietary_type: rule.diet ?? 'unspecified', location: rule.location ?? 'Pantry', unit: rule.unit ?? 'pieces' }
    : { category: 'Other', subcategory: 'Other', dietary_type: 'unspecified', location: 'Pantry', unit: 'pieces' };
}

export function parseQuantity(input: string, fallbackUnit = 'pieces') {
  const match = input.trim().match(/^(\d+(?:[.,]\d+)?)\s*(litres?|liters?|kg|ml|g|l|pieces?|pcs?|bunch(?:es)?|packs?)?$/i);
  if (!match) return null;
  const quantity = Number(match[1].replace(',', '.'));
  const rawUnit = (match[2] || fallbackUnit).toLowerCase();
  const unit = ({ kg: 'kg', g: 'g', ml: 'ml', l: 'L', litre: 'L', liter: 'L', litres: 'L', liters: 'L', piece: 'pieces', pieces: 'pieces', pc: 'pieces', pcs: 'pieces', bunch: 'bunch', bunches: 'bunch', pack: 'pack', packs: 'pack' } as Record<string,string>)[rawUnit] || fallbackUnit;
  return Number.isFinite(quantity) && quantity > 0 ? { quantity, unit } : null;
}
