# Contract changes: `POST /api/genie/chat`

Everything in `specs/003-genie-agent/contracts/genie-api.md` stays, with two changes.

## 1. `meal_slot` in the answer

The JSON answer, and the `done` event when streamed, gain one key:

```json
{"...": "...", "meal_slot": "lunch"}
```

- One of `breakfast`, `lunch`, `snacks`, `dinner`, `late night` when the turn went to the
  model; `null` when it did not (a yes, a vague word, a Confirm press, a limit).
- It is the slot the model was given, as stored on the turn.

## 2. The fixed vague reply

With a preview open, a vague word in either language ("ok", "sure", "theek hai", "ok ji")
answers, word for word:

> Shall I place it? Reply yes (or haan) or tap Confirm.

Spec 003's genie-api contract, spec and quickstart are updated to this wording.

## Words that place an open preview

As before, plus (after normalisation): haan, han, haa, ha, haan ji, ji haan, kar do, order kar
do, confirm karo, theek hai order karo, हाँ, हां, हाँ जी. Above ₹2,000 two separate yes
messages are still needed.
