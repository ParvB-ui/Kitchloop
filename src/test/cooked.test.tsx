import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import RecipeDiscovery from '../RecipeDiscovery';
import { usualAmount } from '../CookedForm';

const reply = (body: unknown, status = 200) => ({ ok: status < 400, status, json: async () => body });
const lassi = { name: 'Banana lassi', time_minutes: 5, meal: 'Breakfast', dietary_type: 'veg', ingredients: ['Bananas', 'Curd'], instructions: ['Blend.'], available: ['Bananas', 'Curd'], missing: [], uses_first: [], match_percent: 100, why: 'Quick.' };
const foods = [{ name: 'Bananas', unit: 'pieces', on_hand: 4, per_person: 1 }, { name: 'Curd', unit: 'pack', on_hand: 1, per_person: null }];

function open(save: () => unknown = () => reply({ foods_updated: 2, leftovers: null, undo: { event_ids: [7, 8], leftovers_id: 9 } }, 201)) {
  const sent: unknown[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url.startsWith('/api/recipes/recommend')) return reply({ recipes: [lassi] });
    if (url.startsWith('/api/recipes/amounts')) return reply({ foods, missing: [] });
    sent.push(JSON.parse(String(init?.body)));
    return save();
  }));
  const onNotice = vi.fn(), onCooked = vi.fn();
  render(<RecipeDiscovery token="t" onNotice={onNotice} onCooked={onCooked} open="Banana lassi"/>);
  return { sent, onNotice, onCooked, user: userEvent.setup() };
}
const start = async (user: ReturnType<typeof userEvent.setup>) => { await user.click(await screen.findByRole('button', { name: 'I cooked this' })); return screen.findByLabelText(/Bananas/); };

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('cooking a dish', () => {
  it('fills in amounts, asks for the ones it cannot know, and saves everything together', async () => {
    const { user, sent, onNotice, onCooked } = open();
    expect(await start(user)).toHaveValue('2');
    await user.selectOptions(screen.getByLabelText('Cooked for'), '3');
    expect(screen.getByLabelText(/Bananas/)).toHaveValue('3');

    await user.click(screen.getByRole('button', { name: 'Update my food' }));
    expect(screen.getByText('Enter an amount, or 0 if you did not use it.')).toBeInTheDocument();
    expect(screen.getByLabelText(/Curd/)).toHaveFocus();
    expect(sent).toEqual([]);

    await user.type(screen.getByLabelText(/Curd/), '0,5');
    await user.selectOptions(screen.getByLabelText(/Leftovers/), '1');
    await user.click(screen.getByRole('button', { name: 'Update my food' }));
    await waitFor(() => expect(onCooked).toHaveBeenCalledOnce());
    expect(sent).toEqual([{ recipe: 'Banana lassi', used: [{ name: 'Bananas', quantity: 3, unit: 'pieces' }, { name: 'Curd', quantity: 0.5, unit: 'pack' }], leftover_portions: 1 }]);
    expect(onNotice).toHaveBeenCalledWith('2 foods updated. 1 portion of leftovers added to your food.', expect.any(Function));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    onNotice.mock.calls[0][1]();
    await waitFor(() => expect(onNotice).toHaveBeenLastCalledWith('Undone. Your food is back as it was.'));
    expect(sent[1]).toEqual({ event_ids: [7, 8], leftovers_id: 9 });
    expect(onCooked).toHaveBeenCalledTimes(2);
  });

  it('keeps what you typed when saving fails or the number of people changes', async () => {
    const { user, onCooked } = open(() => reply({ detail: 'Only 1 pieces of Bananas is recorded in the kitchen.' }, 422));
    const bananas = await start(user);
    await user.clear(bananas); await user.type(bananas, '1');
    await user.type(screen.getByLabelText(/Curd/), '0');
    await user.selectOptions(screen.getByLabelText('Cooked for'), '4');
    await user.click(screen.getByRole('button', { name: 'Update my food' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only 1 pieces of Bananas');
    expect(screen.getByLabelText(/Bananas/)).toHaveValue('1');
    expect(onCooked).not.toHaveBeenCalled();
  });

  it('goes back to the recipe on Escape before closing it', async () => {
    const { user } = open();
    await start(user);
    await user.keyboard('{Escape}');
    expect(screen.getByRole('button', { name: 'I cooked this' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('never suggests more than there is, or an amount nobody could measure', () => {
    const food = (unit: string, on_hand: number, per_person: number | null) => ({ name: 'x', unit, on_hand, per_person });
    expect(usualAmount(food('g', 250, 100), 4)).toBe('250');
    expect(usualAmount(food('bunch', 1, 0.125), 1)).toBe('0.25');
    expect(usualAmount(food('kg', 1, 0.1), 3)).toBe('0.3');
    expect(usualAmount(food('jar', 1, null), 2)).toBe('');
  });
});
