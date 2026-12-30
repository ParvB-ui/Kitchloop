import { apiFetch, errorText, readJson } from './api';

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

/** Today on this device's calendar. toISOString() would give yesterday until 5:30 am in India. */
export function localToday(now = new Date()): string {
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function daysLeft(days: number): string {
  if (days === 0) return 'freshness estimate ends today';
  const count = `${Math.abs(days)} day${Math.abs(days) === 1 ? '' : 's'}`;
  return days < 0 ? `${count} past the freshness estimate` : `about ${count} left`;
}

const PAGE_SIZE = 200;

/** The API returns inventory in pages, so keep asking until a page comes back short. */
export async function fetchAllFoods(token: string): Promise<Food[]> {
  const foods = new Map<number, Food>();
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const response = await apiFetch(`/api/inventory?offset=${offset}&limit=${PAGE_SIZE}`, { headers: { Authorization: `Bearer ${token}` } });
    const { items, detail } = await readJson(response);
    if (!response.ok) throw new Error(errorText(detail, 'Could not load your food. Please try again.'));
    for (const item of items) foods.set(item.id, mapApiFood(item));
    if (items.length < PAGE_SIZE) return [...foods.values()];
  }
}

/** Short freshness label for cards, with the colour it should use. */
export function timeLeft(food: Food): { text: string; tone: 'today' | 'soon' | 'fresh' } {
  if (food.useByPassed) return { text: 'Past its use-by date', tone: 'today' };
  if (food.days < 0) return { text: 'Check it first', tone: 'today' };
  if (food.days === 0) return { text: 'Use today', tone: 'today' };
  return { text: `${food.days} day${food.days === 1 ? '' : 's'} left`, tone: food.days <= 4 ? 'soon' : 'fresh' };
}
