import { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch, readJson } from './api';

type Overview = { foods_purchased: number; foods_consumed: number; foods_wasted: number; purchase_spend_inr: number; waste_percentage: number | null; recorded_waste_value_inr: number; avoided_purchase_count: number; recorded_avoided_purchase_value_inr: number };
type Counts = { consumed_events: number; waste_events: number };
type Trend = { months: (Counts & { month: string })[]; weeks: (Counts & { start: string })[]; waste_by_category: { category: string; recorded_waste_value_inr: number }[]; average_days_to_outcome: number | null; events_recorded: number; preliminary: boolean };
const rupees = (value: number) => `₹${value.toLocaleString('en-IN')}`;
const foods = (count: number) => `${count} ${count === 1 ? 'food' : 'foods'}`;

export default function ImpactAnalytics({ token }: { token: string }) {
  const [days, setDays] = useState(30);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [trend, setTrend] = useState<Trend | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    const headers = { Authorization: `Bearer ${token}` };
    Promise.all([apiFetch(`/api/analytics/overview?days=${days}`, { headers }), apiFetch(`/api/analytics/waste-trends?days=${days}`, { headers })]).then(async ([first, second]) => {
      if (!first.ok || !second.ok) throw new Error('Could not load your history.');
      const [totals, history] = await Promise.all([readJson(first), readJson(second)]);
      if (live) { setOverview(totals); setTrend(history); setError(''); }
    }).catch(problem => { if (live) setError(problem instanceof Error ? problem.message : 'Could not load your history.'); });
    return () => { live = false; };
  }, [token, days, attempt]);
  if (error) return <p className="module-error" role="alert">{error} <button className="text-button" onClick={() => { setError(''); setAttempt(count => count + 1); }}>Try again</button></p>;
  if (!overview || !trend) return <p className="blank" role="status">Loading your history…</p>;

  const byWeek = days <= 90;
  const bars = byWeek
    ? trend.weeks.map(week => ({ ...week, label: new Date(`${week.start}T00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) }))
    : trend.months.map(month => ({ ...month, label: new Date(`${month.month}-02T00:00`).toLocaleDateString(undefined, { month: 'short', year: '2-digit' }) }));
  const costs = trend.waste_by_category.filter(row => row.recorded_waste_value_inr > 0);
  // Prices are optional, so money appears only when some was entered.
  const facts = [
    trend.average_days_to_outcome !== null && ['Days from buying to finishing', `${trend.average_days_to_outcome}`],
    overview.waste_percentage !== null && ['Average share of a food thrown away', `${overview.waste_percentage}%`],
    overview.purchase_spend_inr > 0 && [`Spent on ${foods(overview.foods_purchased)}`, rupees(overview.purchase_spend_inr)],
    overview.recorded_waste_value_inr > 0 && ['Cost of what was thrown away', rupees(overview.recorded_waste_value_inr)],
    overview.avoided_purchase_count > 0 && ['Purchases you skipped', `${overview.avoided_purchase_count}`],
    overview.recorded_avoided_purchase_value_inr > 0 && ['Estimated cost of skipped purchases', rupees(overview.recorded_avoided_purchase_value_inr)],
  ].filter(fact => fact !== false);
  return <div className="impact">
    <div className="impact-lead"><h2>{trend.events_recorded ? `You used ${foods(overview.foods_consumed)} and threw away ${overview.foods_wasted}` : 'Nothing recorded in this time'}</h2>
      <select value={days} onChange={event => setDays(Number(event.target.value))} aria-label="Time shown"><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option><option value={180}>Last 6 months</option><option value={365}>Last 12 months</option></select></div>
    {!trend.events_recorded ? <p className="blank">Mark food as used or thrown away and your history will build up here.</p> : <div className="impact-body">
      <section><p className="chart-key"><span className="used">Used</span><span className="wasted">Thrown away</span><span>{byWeek ? 'Each bar is a week' : 'Each bar is a month'}</span></p>
        <div className="chart-area" aria-hidden="true"><ResponsiveContainer width="100%" height="100%"><BarChart data={bars} margin={{ top: 8, right: 0, left: -28, bottom: 0 }}><CartesianGrid stroke="var(--line)" vertical={false}/><XAxis dataKey="label" tick={{ fill: 'var(--muted)', fontSize: 15 }} axisLine={false} tickLine={false} tickMargin={8} minTickGap={16}/><YAxis allowDecimals={false} tick={{ fill: 'var(--muted)', fontSize: 15 }} axisLine={false} tickLine={false}/><Tooltip cursor={{ fill: 'var(--tile)' }} contentStyle={{ background: 'var(--paper)', color: 'var(--ink)', border: '1px solid var(--line)', borderRadius: 10, fontSize: 15 }} itemStyle={{ color: 'var(--ink)' }}/><Bar dataKey="consumed_events" name="Used" stackId="all" isAnimationActive={false} fill="var(--used)" stroke="var(--paper)" strokeWidth={2} maxBarSize={56}/><Bar dataKey="waste_events" name="Thrown away" stackId="all" isAnimationActive={false} fill="var(--wasted)" stroke="var(--paper)" strokeWidth={2} radius={[4, 4, 0, 0]} maxBarSize={56}/></BarChart></ResponsiveContainer></div>
        <details><summary>See the numbers</summary><table><thead><tr><th scope="col">{byWeek ? 'Week from' : 'Month'}</th><th scope="col">Used</th><th scope="col">Thrown away</th></tr></thead><tbody>{bars.map(bar => <tr key={bar.label}><th scope="row">{bar.label}</th><td>{bar.consumed_events}</td><td>{bar.waste_events}</td></tr>)}</tbody></table></details></section>
      <section><dl>{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        {costs.length > 0 && <><h3>What the waste cost</h3><dl>{costs.map(row => <div key={row.category}><dt>{row.category}</dt><dd>{rupees(row.recorded_waste_value_inr)}</dd></div>)}</dl></>}
        {trend.preliminary && <p className="insight-note">This comes from only {trend.events_recorded} {trend.events_recorded === 1 ? 'record' : 'records'}, so treat it as an early guess.</p>}</section>
    </div>}
  </div>;
}
