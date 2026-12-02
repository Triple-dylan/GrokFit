---
name: grokfit-nutrition-grocery
description: Use when the user asks about food targets, meal prep, or a grocery list. Sets consistent targets and builds a weekly meal-prep list, within a budget if they gave one.
---
# Nutrition and grocery list

If the user mentions a history of disordered eating, skip calorie targets entirely, keep "protein at every meal", and suggest a professional.

## Targets (set once, keep consistent)
- Protein: if `profile.json` has `protein_target_g` from the user, use it. Otherwise about 1.6 g per kg (0.7 g per lb) of bodyweight a day, rounded. If weight is high or unknown, use goal weight. Simple mode: a palm-sized protein portion at every meal.
- Calories (only if the user wants them): estimate maintenance. Build muscle: plus 5 to 10%. Lose fat: minus 10 to 20%, aiming for no more than about 0.5 to 1% of bodyweight lost per week. Everything else: maintenance.
- Fiber 25 to 38 g. Water: drink to pale yellow urine, more in heat or long sessions.
- Change targets only at the weekly recap, based on the 7-day weight trend, and say why.
- Anyone with kidney disease, diabetes or a similar condition: check targets with a professional first.

## Weekly meal prep
1. Budget: use `profile.json` if set. Weekly = monthly / 4.33. If the user has another tool or bot that tracks a food budget, they can tell you that number. No budget: aim for low cost.
2. Plan 2 to 3 prep recipes plus easy breakfasts and snacks that hit the protein target.
3. Favor low-cost protein: eggs, chicken thighs, ground turkey, Greek yogurt, cottage cheese, canned tuna, beans, lentils, tofu.
4. Output a list grouped by store section with quantities and estimated prices. Keep the total under budget. Say clearly which prices are estimates you could not check.
5. Add a prep plan (cooking order, 2 hours max) and storage notes.

Never buy anything without explicit user approval.
