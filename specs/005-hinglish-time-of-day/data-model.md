# Data model: Hinglish and time-of-day suggestions

## New columns (migration 0003)

| Table | Column | Type | Rules |
|---|---|---|---|
| `users` | `fixed_clock` | `time`, nullable | Set only by `POST /api/eval/token` with `clock`; null for every other user. Read only by `meal_slot`. |
| `turns` | `meal_slot` | `text`, nullable | One of `breakfast`, `lunch`, `snacks`, `dinner`, `late night` (check constraint); null when the turn never reached the model. |

Both columns are nullable, so existing rows need no backfill and the migration is reversible
(drop both).

## Meal slot

| IST time | Slot |
|---|---|
| 00:00–05:59 | late night |
| 06:00–10:59 | breakfast |
| 11:00–15:59 | lunch |
| 16:00–18:59 | snacks |
| 19:00–23:59 | dinner |

Worked out once per turn from `rules.now()` in IST, or from the user's `fixed_clock`.

## Word lists (normalised form)

- **YES** (adds): haan, han, haa, ha, haan ji, ji haan, kar do, order kar do, confirm karo,
  theek hai order karo, हाँ, हां, हाँ जी. English words unchanged.
- **VAGUE** (adds): theek hai, ok ji. English words unchanged.
- **Cancel phrases** (already matched; now tested): cancel karo, order cancel kar do, mat bhejo,
  order mat bhejo.
- **Refusals** (no list; go to the model and place nothing): nahi, ruko, mat karo, abhi nahi,
  and any approval with a change.

## Fixed vague reply

"Shall I place it? Reply yes (or haan) or tap Confirm." for every user and every vague word.
All other code-written replies are unchanged and in English.
