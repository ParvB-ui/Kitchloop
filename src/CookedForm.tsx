import { useEffect, useRef, useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { apiFetch, errorText, readJson } from './api';

type CookFood = { name: string; unit: string; on_hand: number; per_person: number | null };
export type Undo = { event_ids: number[]; leftovers_id: number | null };
type Amounts = { foods: CookFood[]; missing: string[] };

const steps: Record<string, number> = { g: 5, ml: 5, kg: 0.05, l: 0.05, bunch: 0.25 };

/** A sensible amount to start from: rounded to something you could measure, and never more than there is. */
export function usualAmount(food: CookFood, people: number): string {
  if (food.per_person === null) return '';
  const step = steps[food.unit.trim().toLowerCase()] ?? 0.5;
  const rounded = Math.max(step, Math.round(food.per_person * people / step) * step);
  return String(Number(Math.min(rounded, food.on_hand).toFixed(3)));
}

const counts = (most: number) => Array.from({ length: most }, (_, i) => i + 1);

export default function CookedForm({ token, recipe, onBack, onCooked }: { token: string; recipe: string; onBack: () => void; onCooked: (message: string, undo: Undo) => void }) {
  const [amounts, setAmounts] = useState<Amounts | null>(null);
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [people, setPeople] = useState(2);
  const [leftovers, setLeftovers] = useState(0);
  const [wrong, setWrong] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const form = useRef<HTMLFormElement>(null);

  useEffect(() => { heading.current?.focus(); }, []);
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const response = await apiFetch(`/api/recipes/amounts?name=${encodeURIComponent(recipe)}`, { headers: { Authorization: `Bearer ${token}` } });
        const data = await readJson(response);
        if (!response.ok) throw new Error(errorText(data.detail, 'Could not load your food for this dish.'));
        if (live) setAmounts(data);
      } catch (e) { if (live) setError(e instanceof Error ? e.message : 'Could not load your food for this dish.'); }
    })();
    return () => { live = false; };
  }, [token, recipe]);

  const valueOf = (food: CookFood) => typed[food.name] ?? usualAmount(food, people);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!amounts || busy) return;
    const problems: Record<string, string> = {};
    const used: { name: string; quantity: number; unit: string }[] = [];
    for (const food of amounts.foods) {
      const text = valueOf(food).trim().replace(',', '.');
      const quantity = Number(text);
      if (!text || !Number.isFinite(quantity) || quantity < 0) problems[food.name] = 'Enter an amount, or 0 if you did not use it.';
      else if (quantity > food.on_hand) problems[food.name] = `You have ${food.on_hand} ${food.unit}.`;
      else if (quantity > 0) used.push({ name: food.name, quantity, unit: food.unit });
    }
    setWrong(problems); setError('');
    const first = amounts.foods.findIndex(food => problems[food.name]);
    if (first >= 0) { form.current?.querySelectorAll<HTMLInputElement>('.cooked-foods input')[first]?.focus(); return; }
    if (!used.length) { setError('Enter how much you used of at least one food.'); return; }
    setBusy(true);
    try {
      const response = await apiFetch('/api/recipes/cooked', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body: JSON.stringify({ recipe, used, leftover_portions: leftovers }) });
      const data = await readJson(response);
      if (!response.ok) throw new Error(errorText(data.detail, 'Could not save this. Nothing was changed.'));
      onCooked(`${used.length} ${used.length === 1 ? 'food' : 'foods'} updated.${leftovers ? ` ${leftovers} ${leftovers === 1 ? 'portion' : 'portions'} of leftovers added to your food.` : ''}`, data.undo);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not save this. Nothing was changed.'); setBusy(false); }
  }

  return <form className="cooked" ref={form} onSubmit={save} noValidate>
    <div className="modal-head"><div><h2 ref={heading} tabIndex={-1}>What did you use?</h2><p>{recipe}</p></div><button type="button" className="icon-button" onClick={onBack} aria-label="Back to the recipe"><X size={20}/></button></div>
    {!amounts && !error && <p role="status">Checking your food…</p>}
    {amounts && <>
      <label className="cooked-choice"><span>Cooked for</span><select value={people} onChange={e => setPeople(Number(e.target.value))}>{counts(8).map(n => <option key={n} value={n}>{n} {n === 1 ? 'person' : 'people'}</option>)}</select></label>
      <ul className="cooked-foods">{amounts.foods.map((food, i) => <li key={food.name}>
        <label htmlFor={`used-${i}`}><b>{food.name}</b><small>You have {food.on_hand} {food.unit}</small></label>
        <div><input id={`used-${i}`} type="text" inputMode="decimal" autoComplete="off" value={valueOf(food)} aria-invalid={Boolean(wrong[food.name])} aria-describedby={wrong[food.name] ? `used-${i}-problem` : undefined} onFocus={e => e.target.select()} onChange={e => setTyped(all => ({ ...all, [food.name]: e.target.value }))}/><span>{food.unit}</span></div>
        {wrong[food.name] && <p id={`used-${i}-problem`}>{wrong[food.name]}</p>}
      </li>)}</ul>
      {amounts.missing.length > 0 && <p className="cooked-note">Not in your food, so not counted: {amounts.missing.join(', ')}.</p>}
      <label className="cooked-choice"><span>Leftovers<small>Kept in the fridge, best within 2 days</small></span><select value={leftovers} onChange={e => setLeftovers(Number(e.target.value))}><option value={0}>None</option>{counts(8).map(n => <option key={n} value={n}>{n} {n === 1 ? 'portion' : 'portions'}</option>)}</select></label>
    </>}
    {error && <p className="module-error" role="alert">{error}</p>}
    <div className="modal-footer recipe-cook"><button type="button" className="cancel-button" onClick={onBack}>Back</button><button className="add-button" disabled={!amounts || busy}>{busy ? 'Saving…' : 'Update my food'}</button></div>
  </form>;
}
