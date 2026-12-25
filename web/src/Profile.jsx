import { useState } from "react";
import { send } from "./api.js";

// The server's lists (src/twiggy/rules.py); it checks them again on every save.
const DIETS = ["veg", "nonveg", "jain", "eggetarian"];
const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"];
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

export const EMPTY = { diet: "veg", allergens: [], city: "Bengaluru", budget: "" };

// What the API takes: budget in whole rupees, or null for none.
export const profileBody = (p) => ({
  diet: p.diet,
  allergens: p.allergens,
  city: p.city,
  budget: p.budget === "" || p.budget == null ? null : Number(p.budget),
});

export function ProfileFields({ value, onChange }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  const toggle = (a) =>
    set(
      "allergens",
      value.allergens.includes(a) ? value.allergens.filter((x) => x !== a) : [...value.allergens, a],
    );
  return (
    <>
      <label>
        Diet
        <select value={value.diet} onChange={(e) => set("diet", e.target.value)}>
          {DIETS.map((d) => (
            <option key={d}>{d}</option>
          ))}
        </select>
      </label>
      <label>
        City
        <select value={value.city} onChange={(e) => set("city", e.target.value)}>
          {CITIES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
      <label>
        Budget per order (₹, optional)
        <input
          type="number"
          min="1"
          step="1"
          value={value.budget ?? ""}
          onChange={(e) => set("budget", e.target.value)}
        />
      </label>
      <fieldset>
        <legend>Allergens</legend>
        {ALLERGENS.map((a) => (
          <label key={a} className="check">
            <input
              type="checkbox"
              checked={value.allergens.includes(a)}
              onChange={() => toggle(a)}
            />
            {a.replace("_", " ")}
          </label>
        ))}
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
          <dd>{user.diet}</dd>
          <dt>City</dt>
          <dd>{user.city}</dd>
          <dt>Budget</dt>
          <dd>{user.budget ? `₹${user.budget}` : "none"}</dd>
          <dt>Allergens</dt>
          <dd>{user.allergens.length ? user.allergens.map((a) => a.replace("_", " ")).join(", ") : "none"}</dd>
        </dl>
        <button className="quiet" onClick={() => setDraft({ ...user, budget: user.budget ?? "" })}>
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
      <ProfileFields value={draft} onChange={setDraft} />
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button type="submit">Save profile</button>
        <button type="button" className="quiet" onClick={() => setDraft(null)}>
          Cancel
        </button>
      </div>
    </form>
  );
}
