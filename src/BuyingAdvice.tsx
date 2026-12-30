import { useEffect, useState } from 'react';
import { Check, Plus } from 'lucide-react';
import FoodPhoto from './FoodPhoto';
import { fetchAdvice, type Advice } from './advice';
import { ingredientKey } from './foodInference';

type Props = {
  token: string; listed: string[]; busy: boolean;
  /** Goes up after each purchase, so the amounts at home are checked again. */
  purchases: number;
  onAdd: (name: string, quantity: number, unit: string) => Promise<boolean>;
};
export default function BuyingAdvice({ token, listed, busy, purchases, onAdd }: Props) {
  const [items, setItems] = useState<Advice[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    fetchAdvice(token).then(found => { if (live) { setItems(found.filter(item => !item.running_low)); setError(''); } }).catch(problem => { if (live) setError(problem instanceof Error ? problem.message : 'Could not load buying suggestions.'); });
    return () => { live = false; };
  }, [token, purchases]);
  const onList = new Set(listed.map(ingredientKey));
  return <section className="panel buying-advice"><h2>Buy what you’ll finish</h2>
    {error && <p className="module-error" role="alert">{error}</p>}
    {!items && !error && <p role="status">Checking what you finish…</p>}
    {items?.length === 0 && <p>Mark food as used or wasted in My food. Once you’ve finished the same food twice, you’ll see how much to buy next time.</p>}
    {items && items.length > 0 && <ul>{items.map(item => <li key={`${item.name}-${item.unit}`}>
      <FoodPhoto name={item.name} group={item.subcategory}/>
      <div><h3>{item.name}</h3><p className={item.kind}>{item.reason}</p></div>
      {onList.has(ingredientKey(item.name)) ? <span><Check size={18} aria-hidden="true"/>On your list</span>
        : item.kind === 'skip' ? <span>Skip for now</span>
        : <button className="soft-button" disabled={busy} onClick={() => void onAdd(item.name, item.suggested_quantity, item.unit)} aria-label={`Add ${item.suggested_quantity} ${item.unit} of ${item.name} to your list`}><Plus size={18} aria-hidden="true"/>{item.suggested_quantity} {item.unit}</button>}
    </li>)}</ul>}
  </section>;
}
