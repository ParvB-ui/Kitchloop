import { apiFetch, errorText, readJson } from './api';

export type Advice = {
  name: string; category: string; subcategory: string; dietary_type: string; location: string; unit: string;
  typical_quantity: number; suggested_quantity: number; on_hand: number; times_finished: number;
  kind: 'less' | 'usual' | 'skip'; reason: string; last_bought: string;
  /** Already shown under Running low, so the shopping page leaves it out. */
  running_low?: boolean;
};

/** Foods this household has finished at least twice, with how much to buy next time. */
export async function fetchAdvice(token: string): Promise<Advice[]> {
  const response = await apiFetch('/api/intelligence/buying-advice', { headers: { Authorization: `Bearer ${token}` } });
  const body = await readJson(response);
  if (!response.ok) throw new Error(errorText(body.detail, 'Could not load buying suggestions.'));
  return body.items;
}

export type LowFood = {
  name: string; category: string; subcategory: string; unit: string; suggested_quantity: number;
  every_days: number; reason: string; on_list: boolean;
  /** True when the last of it was recorded as used, rather than guessed. */
  certain: boolean;
};

/** Regularly bought foods that will probably not cover tomorrow. */
export async function fetchRunningLow(token: string): Promise<LowFood[]> {
  const response = await apiFetch('/api/intelligence/running-low', { headers: { Authorization: `Bearer ${token}` } });
  const body = await readJson(response);
  if (!response.ok) throw new Error(errorText(body.detail, 'Could not check what is running low.'));
  return body.items;
}

export async function stillHave(token: string, name: string): Promise<void> {
  const response = await apiFetch('/api/intelligence/running-low/still-have', { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
  if (!response.ok) throw new Error(errorText((await readJson(response)).detail, 'Could not save that.'));
}
