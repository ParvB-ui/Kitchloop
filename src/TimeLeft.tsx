import { timeLeft, type Food } from './food';

/** How long a food has left, as words and a small dial. */
export default function TimeLeft({ food }: { food: Food }) {
  const left = timeLeft(food);
  const around = 2 * Math.PI * 6;
  const share = food.days / Math.max(food.freshness_days ?? 7, 1);
  return <p className={`time-left ${left.tone}`}><svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="6" strokeDasharray={`${around * Math.min(1, Math.max(.07, share))} ${around}`} transform="rotate(-90 8 8)"/></svg>{left.text}</p>;
}
