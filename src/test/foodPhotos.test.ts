import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { dishPhoto, foodPhoto } from '../FoodPhoto';
import { inferFoodDetails } from '../foodInference';

const photoOf = (name: string) => foodPhoto(name, inferFoodDetails(name).subcategory);

it('has a photo for every recipe in the API', () => {
  const recipes = readFileSync('backend/app/main.py', 'utf8').match(/\nRECIPES\b[\s\S]*?\n\]/)![0];
  const names = [...recipes.matchAll(/"name"\s*:\s*"([^"]+)"/g)].map(match => match[1]);
  expect(names).toHaveLength(20);
  expect(names.filter(name => !dishPhoto(name))).toEqual([]);
});

it.each(['Red onions', 'Potatoes', 'Carrots', 'Cucumbers', 'Garlic', 'Green peas', 'Frozen peas', 'Apples', 'Oranges', 'Lemons', 'Basmati rice',
  'Rolled oats', 'Pasta', 'Chickpeas', 'Canned chickpeas', 'Fish fillet', 'Fresh coriander', 'Greek yogurt', 'Curd', 'Turmeric powder'])('shows a photo of %s', name => {
  expect(photoOf(name)).toBeTruthy();
});

it.each(['Rice flour', 'Sweet potatoes', 'Spring onions', 'Fish fingers', 'Garlic powder', 'Coriander powder', 'Apple juice', 'Tomato soup'])('does not show the wrong photo for %s', name => {
  expect(photoOf(name)).toBeUndefined();
});

it('shows the dish for leftovers of a recipe', () => {
  expect(foodPhoto('Banana pancakes', 'Leftovers')).toBe(dishPhoto('Banana pancakes'));
});
