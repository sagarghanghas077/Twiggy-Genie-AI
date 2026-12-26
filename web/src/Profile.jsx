import { useState } from "react";
import { send } from "./api.js";

// The server's lists (src/twiggy/rules.py); it checks them again on every save.
const DIETS = { veg: "Veg", nonveg: "Non-veg", jain: "Jain", eggetarian: "Eggetarian" };
const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"];
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const named = (a) => a[0].toUpperCase() + a.slice(1).replace("_", " "); // "tree_nut" is "Tree nut"

export const EMPTY = { diet: "veg", allergens: [], city: "Bengaluru", budget: "" };

// What the API takes: budget in whole rupees, or null for none.
export const profileBody = (p) => ({
  diet: p.diet,
  allergens: p.allergens,
  city: p.city,
  budget: p.budget === "" || p.budget == null ? null : Number(p.budget),
});

// `wrap`: the diet as chips that wrap, for the narrow side panel.
export function ProfileFields({ value, onChange, wrap = false }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  const toggle = (a) =>
    set(
      "allergens",
      value.allergens.includes(a) ? value.allergens.filter((x) => x !== a) : [...value.allergens, a],
    );
  return (
    <>
      <fieldset className="fld">
        <legend className="lab">Diet</legend>
        <div className={wrap ? "chips" : "seg"}>
          {Object.entries(DIETS).map(([d, label]) => (
            <button key={d} type="button" aria-pressed={value.diet === d} onClick={() => set("diet", d)}>
              {label}
            </button>
          ))}
        </div>
      </fieldset>
      <div className={wrap ? "" : "two"}>
        <label className="fld">
          <span className="lab">City</span>
          <select className="inp" value={value.city} onChange={(e) => set("city", e.target.value)}>
            {CITIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="fld">
          <span className="lab">
            Budget per order <i>(₹, optional)</i>
          </span>
          <input
            className="inp"
            type="number"
            min="1"
            step="1"
            inputMode="numeric"
            value={value.budget ?? ""}
            onChange={(e) => set("budget", e.target.value)}
          />
        </label>
      </div>
      <fieldset className="fld">
        <legend className="lab">Allergens</legend>
        <div className="chips">
          {ALLERGENS.map((a) => (
            <button key={a} type="button" aria-pressed={value.allergens.includes(a)} onClick={() => toggle(a)}>
              {named(a)}
            </button>
          ))}
        </div>
      </fieldset>
    </>
  );
}

export default function Profile({ user, onSaved }) {
  const [draft, setDraft] = useState(null); // null: showing, not editing
  const [error, setError] = useState("");

  if (!draft) {
    return (
      <section className="panel">
        <h2>Your profile</h2>
        <dl>
          <dt>Diet</dt>
          <dd>{DIETS[user.diet] ?? user.diet}</dd>
          <dt>City</dt>
          <dd>{user.city}</dd>
          <dt>Budget</dt>
          <dd>{user.budget ? `₹${user.budget}` : "None"}</dd>
          <dt>Allergens</dt>
          <dd>{user.allergens.length ? user.allergens.map(named).join(", ") : "None"}</dd>
        </dl>
        <button className="btn q s" onClick={() => setDraft({ ...user, budget: user.budget ?? "" })}>
          Edit profile
        </button>
      </section>
    );
  }

  async function save(e) {
    e.preventDefault();
    try {
      const body = profileBody(draft);
      // a saved position belongs to the old city, and the page has no map to set a new one
      if (draft.city !== user.city) Object.assign(body, { lat: null, lng: null });
      onSaved(await send("/api/me", "PUT", body));
      setDraft(null);
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <form className="panel" onSubmit={save}>
      <h2>Your profile</h2>
      <ProfileFields value={draft} onChange={setDraft} wrap />
      {error && <p className="note err">{error}</p>}
      <div className="row">
        <button type="submit" className="btn s">
          Save profile
        </button>
        <button type="button" className="btn q s" onClick={() => setDraft(null)}>
          Cancel
        </button>
      </div>
    </form>
  );
}
