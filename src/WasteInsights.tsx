import { useEffect, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { apiFetch, readJson } from './api';
import FoodPhoto from './FoodPhoto';
import TimeLeft from './TimeLeft';
import { mapApiFood, type Food } from './food';

type Risk = { food: Food; risk: string; reason: string };
type FoodHistory = { name: string; subcategory: string; times_bought: number; wasted_percent: number };
type Report = { foods: FoodHistory[]; preliminary: boolean; recorded_events: number; wasted_value_inr: number };
const outcome = (percent: number) => percent === 0 ? 'All used' : percent === 100 ? 'All thrown away' : `${percent}% thrown away`;

export default function WasteInsights({ token, onShop }: { token: string; onShop: () => void }) {
  const [risks, setRisks] = useState<Risk[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    const headers = { Authorization: `Bearer ${token}` };
    Promise.all([apiFetch('/api/intelligence/waste-risk', { headers }), apiFetch('/api/intelligence/household-report', { headers })]).then(async ([first, second]) => {
      if (!first.ok || !second.ok) throw new Error('Could not load your food history.');
      const [risk, history] = await Promise.all([readJson(first), readJson(second)]);
      if (!live) return;
      setRisks(risk.items.map((row: any) => ({ food: mapApiFood(row.item), risk: row.risk, reason: row.reason })));
      setReport(history);
    }).catch(problem => { if (live) setError(problem instanceof Error ? problem.message : 'Could not load your food history.'); });
    return () => { live = false; };
  }, [token]);
  if (error) return <p className="module-error" role="alert">{error}</p>;
  if (!report) return <p className="blank" role="status">Loading your food history…</p>;
  // One purchase could be a one-off, so only a repeat gets the headline.
  const worst = report.foods.find(food => food.wasted_percent >= 25 && food.times_bought > 1);
  const likely = risks.filter(row => row.risk !== 'low').slice(0, 4);
  return <div className="insights">
    {worst && <section className="waste-lead"><FoodPhoto name={worst.name} group={worst.subcategory}/><div><h2>{worst.wasted_percent}% of your {worst.name.toLowerCase()} was thrown away</h2><p>That is over {worst.times_bought} purchases. Buy a smaller amount, or pick a dish for it on the day you shop.</p><button onClick={onShop}>See how much to buy</button></div></section>}
    {likely.length > 0 && <section><h2>Use these before they go</h2><ul className="likely">{likely.map(({ food, reason }) => <li key={food.id}><FoodPhoto name={food.name} group={food.subcategory}/><div><h3>{food.name}</h3><p>{reason}</p><TimeLeft food={food}/></div></li>)}</ul></section>}
    <section><h2>What gets used and what doesn’t</h2>
      {report.foods.length ? <><p className="chart-key"><span className="used">Used</span><span className="wasted">Thrown away</span></p>
        <ul className="usage">{report.foods.map(food => <li key={food.name + food.subcategory}><FoodPhoto name={food.name} group={food.subcategory}/><b>{food.name}</b><span className="share" aria-hidden="true">{food.wasted_percent < 100 && <i className="used" style={{ flexGrow: 100 - food.wasted_percent }}/>}{food.wasted_percent > 0 && <i className="wasted" style={{ flexGrow: food.wasted_percent }}/>}</span><span>{outcome(food.wasted_percent)}</span></li>)}</ul></>
        : <div className="blank"><p>Mark food as used or thrown away and this will show what to buy less of.</p><button className="text-button" onClick={onShop}>Go to your shopping list <ArrowRight size={18} aria-hidden="true"/></button></div>}
      {report.wasted_value_inr > 0 && <p className="insight-note">The food you threw away cost ₹{report.wasted_value_inr.toLocaleString('en-IN')}, from the prices you entered.</p>}
      {report.preliminary && report.foods.length > 0 && <p className="insight-note">This comes from only {report.recorded_events} {report.recorded_events === 1 ? 'record' : 'records'}, so treat it as an early guess.</p>}
    </section>
  </div>;
}
