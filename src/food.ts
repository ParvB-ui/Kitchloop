export type Food = {
  id: number; name: string; category: string; subcategory: string;
  dietary_type: 'veg'|'non_veg'|'egg'|'unspecified';
  qty: number; unit: string; place: string; days: number; bought: string; price: number;
  purchased_on?: string|null; freshness_days?: number; use_by?: string|null; best_before?: string|null;
  opened?: boolean; notes?: string; useByPassed?: boolean;
  state: 'fresh'|'soon'|'urgent';
};

export function mapApiFood(x: any, bought = 'Recently'): Food {
  const days = x.freshness.days_remaining;
  return {
    id: x.id, name: x.name, category: x.category, subcategory: x.subcategory ?? 'Other',
    dietary_type: x.dietary_type ?? 'unspecified', qty: x.quantity, unit: x.unit, place: x.location,
    days, bought, price: x.price_inr, purchased_on: x.purchased_on, freshness_days: x.freshness_days,
    use_by: x.use_by, best_before: x.best_before, opened: x.opened, notes: x.notes,
    useByPassed: x.freshness.status === 'use_by_passed',
    state: days <= 1 ? 'urgent' : days <= 4 ? 'soon' : 'fresh',
  };
}

const PAGE_SIZE = 200;

/** The API returns inventory in pages, so keep asking until a page comes back short. */
export async function fetchAllFoods(token: string): Promise<Food[]> {
  const foods = new Map<number, Food>();
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const response = await fetch(`/api/inventory?offset=${offset}&limit=${PAGE_SIZE}`, { headers: { Authorization: `Bearer ${token}` } });
    if (!response.ok) throw new Error('Could not load your food. Please try again.');
    const { items } = await response.json();
    for (const item of items) foods.set(item.id, mapApiFood(item));
    if (items.length < PAGE_SIZE) return [...foods.values()];
  }
}
