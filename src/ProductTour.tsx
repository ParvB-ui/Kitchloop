import { useEffect, useRef, useState } from 'react';
import { useEscape } from './useEscape';
import { ArrowLeft, ArrowRight, Check, X } from 'lucide-react';

export type TourPage = 'Overview'|'My food'|'Eat first'|'Waste insights'|'Recipes'|'Shopping list'|'Your impact'|'Receipt scan'|'Household';

type TourStep = { target: string; page: TourPage; title: string; body: string };
type Rect = { top: number; left: number; width: number; height: number };

const steps: TourStep[] = [
  { target: 'overview', page: 'Overview', title: 'Welcome to your kitchen', body: 'Kitchloop brings your food list, gentle freshness reminders, meal ideas and shopping tools together.' },
  { target: 'add-food', page: 'Overview', title: 'Start by adding what you have', body: 'Type a food name and quantity. Kitchloop suggests its food group, unit and storage area; you can edit details later.' },
  { target: 'scan-home', page: 'Overview', title: 'Scan a package or grocery list', body: 'Open Scan a receipt to read a product label, shopping list, or receipt. Kitchloop suggests inventory or shopping list and asks you to review before saving.' },
  { target: 'my-food', page: 'My food', title: 'Keep your inventory up to date', body: 'Search and filter your food, adjust what is on hand, and record items as used or wasted.' },
  { target: 'eat-first', page: 'Eat first', title: 'See what may need attention', body: 'This view sorts items by freshness estimates. Check the food and its package; these estimates are reminders, not safety advice.' },
  { target: 'recipes', page: 'Recipes', title: 'Find ideas for the food you have', body: 'Browse recipe ideas, see which ingredients are already in your kitchen, and open a recipe for its steps.' },
  { target: 'shopping', page: 'Shopping list', title: 'Make the next shop easier', body: 'Add items to your list, review what is already at home, and see how much to buy based on what your household finishes.' },
  { target: 'receipt', page: 'Receipt scan', title: 'Review a receipt, product, or list', body: 'Text is read in your browser and routed to inventory or the shopping list. Check every suggestion before saving; product and list photos stay in your browser.' },
  { target: 'insights', page: 'Waste insights', title: 'Learn from what your household logs', body: 'See patterns from recorded use and waste. Early insights are labeled clearly and are not presented as measured savings.' },
  { target: 'impact', page: 'Your impact', title: 'See your recorded history', body: 'Explore purchases, food used, waste and avoided purchases. These totals reflect what your household entered.' },
  { target: 'household', page: 'Household', title: 'Share a kitchen with others', body: 'Manage household members and invitations here. Invite links are shared manually.' },
  { target: 'appearance', page: 'Overview', title: 'Make it comfortable to use', body: 'Switch between the light and dark appearance from the sun or moon button in the top bar.' },
  { target: 'notifications', page: 'Overview', title: 'Check your reminders', body: 'Open the bell to read household reminders, mark them as read or dismiss them.' },
];

export default function ProductTour({ userId, restartKey, paused, onNavigate }: { userId: number|string; restartKey: number; paused: boolean; onNavigate: (page: TourPage) => void }) {
  const storageKey = `kitchloop-guide-complete-${userId}`;
  const [stepIndex, setStepIndex] = useState<number|null>(() => {
    try { return localStorage.getItem(storageKey) ? null : 0; } catch { return 0; }
  });
  const [targetRect, setTargetRect] = useState<Rect|null>(null);
  const [popupPosition, setPopupPosition] = useState<{ top: number; left: number }|null>(null);
  const previousRestartKey = useRef(restartKey);

  useEffect(() => {
    if (previousRestartKey.current !== restartKey) {
      previousRestartKey.current = restartKey;
      if (restartKey > 0) setStepIndex(0);
    }
  }, [restartKey]);

  const step = stepIndex === null ? null : steps[stepIndex];
  useEffect(() => {
    if (!step) return;
    onNavigate(step.page);
    let revealTimer = 0;
    let measureTimer = 0;
    const measure = () => {
      const target = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
      if (!target) { setTargetRect(null); setPopupPosition(null); return; }
      const r = target.getBoundingClientRect();
      const nextRect = { top: r.top, left: r.left, width: r.width, height: r.height };
      setTargetRect(nextRect);
      const popupWidth = Math.min(350, window.innerWidth - 28);
      const left = Math.max(14, Math.min(r.left + r.width / 2 - popupWidth / 2, window.innerWidth - popupWidth - 14));
      const estimatedHeight = 245;
      const top = r.bottom + 14 + estimatedHeight < window.innerHeight ? r.bottom + 14 : Math.max(14, r.top - estimatedHeight - 14);
      setPopupPosition({ top, left });
    };
    revealTimer = window.setTimeout(() => {
      const target = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
      target?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      measureTimer = window.setTimeout(measure, 320);
    }, 60);
    const onViewportChange = () => measure();
    window.addEventListener('resize', onViewportChange);
    window.addEventListener('scroll', onViewportChange, true);
    return () => {
      window.clearTimeout(measureTimer);
      window.clearTimeout(revealTimer);
      window.removeEventListener('resize', onViewportChange);
      window.removeEventListener('scroll', onViewportChange, true);
    };
  }, [stepIndex, step?.target, step?.page, onNavigate]);

  const finish = () => {
    try { localStorage.setItem(storageKey, 'complete'); } catch { /* The tour can still finish when storage is unavailable. */ }
    setStepIndex(null);
    setTargetRect(null);
  };
  useEscape(step !== null && !paused, finish);
  if (!step || stepIndex === null || paused) return null;
  const goTo = (index: number) => setStepIndex(Math.max(0, Math.min(steps.length - 1, index)));
  const highlightStyle = targetRect ? { top: targetRect.top - 5, left: targetRect.left - 5, width: targetRect.width + 10, height: targetRect.height + 10 } : undefined;

  return <>
    {targetRect ? <div className="tour-highlight" style={highlightStyle} aria-hidden="true"/> : <div className="tour-shade" aria-hidden="true"/>}
    <section className={`tour-card ${popupPosition ? '' : 'tour-card-centered'}`} style={popupPosition ?? undefined} role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-body">
      <div className="tour-card-top"><span>{stepIndex + 1} of {steps.length}</span><button className="tour-skip" onClick={finish}>Skip guide <X size={13}/></button></div>
      <div className="tour-progress" aria-hidden="true"><i style={{ width: `${((stepIndex + 1) / steps.length) * 100}%` }}/></div>
      <h2 id="tour-title">{step.title}</h2><p id="tour-body">{step.body}</p>
      <div className="tour-actions">
        {stepIndex > 0 ? <button className="tour-previous" onClick={() => goTo(stepIndex - 1)}><ArrowLeft size={14}/>Previous</button> : <span/>}
        {stepIndex < steps.length - 1 ? <button className="tour-next" onClick={() => goTo(stepIndex + 1)}>Next<ArrowRight size={14}/></button> : <button className="tour-next" onClick={finish}>Got it<Check size={14}/></button>}
      </div>
    </section>
  </>;
}
