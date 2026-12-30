import { useEffect, useState } from 'react';
import { Check, Plus } from 'lucide-react';
import FoodPhoto from './FoodPhoto';
import { fetchRunningLow, stillHave, type LowFood } from './advice';
import { ingredientKey } from './foodInference';

type Props = {
  token: string; busy?: boolean;
  /** Checked again whenever this changes, for example after food is added or used. */
  refresh: unknown;
  /** Names on the open list, when the page already has them. */
  listed?: string[];
  onAdd: (name: string, quantity: number, unit: string) => Promise<boolean>;
  onNotice: (message: string) => void;
};
export default function RunningLow({ token, busy = false, refresh, listed, onAdd, onNotice }: Props) {
  const [items, setItems] = useState<LowFood[]>([]);
  const [working, setWorking] = useState(false);
  // Extra help only: if it cannot load, the page around it still works.
  useEffect(() => { let live = true; fetchRunningLow(token).then(found => { if (live) setItems(found); }).catch(() => {}); return () => { live = false; }; }, [token, refresh]);
  if (!items.length) return null;
  const onList = (item: LowFood) => listed ? listed.some(name => ingredientKey(name) === ingredientKey(item.name)) : item.on_list;
  async function add(item: LowFood) {
    setWorking(true);
    try { if (await onAdd(item.name, item.suggested_quantity, item.unit)) setItems(all => all.map(other => other === item ? { ...item, on_list: true } : other)); } finally { setWorking(false); }
  }
  async function keep(item: LowFood) {
    setWorking(true);
    try { await stillHave(token, item.name); setItems(all => all.filter(other => other !== item)); onNotice(`OK, we’ll ask about ${item.name.toLowerCase()} again in a few days.`); }
    catch (problem) { onNotice(problem instanceof Error ? problem.message : 'Could not save that.'); }
    finally { setWorking(false); }
  }
  return <section className="running-low"><div className="home-heading"><div><h2>Running low?</h2><p>A guess from how often you buy these</p></div></div>
    <ul>{items.map(item => <li key={`${item.name}-${item.unit}`}>
      <FoodPhoto name={item.name} group={item.subcategory}/>
      <div><h3>{item.name}</h3><p>{item.reason}</p></div>
      <div className="running-low-actions">
        {onList(item) ? <span><Check size={18} aria-hidden="true"/>On your list</span> : <>
          <button className="text-button" disabled={busy || working} onClick={() => void keep(item)} aria-label={item.certain ? `Not buying ${item.name} for now` : `Still have some ${item.name}`}>{item.certain ? 'Not for now' : 'Still have some'}</button>
          <button className="soft-button" disabled={busy || working} onClick={() => void add(item)} aria-label={`Add ${item.suggested_quantity} ${item.unit} of ${item.name} to your list`}><Plus size={18} aria-hidden="true"/>{item.suggested_quantity} {item.unit}</button></>}
      </div>
    </li>)}</ul>
  </section>;
}
