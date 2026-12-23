import { useState } from "react";
import { send } from "./api.js";
import { EMPTY, ProfileFields, profileBody } from "./Profile.jsx";

const WAYS = { test: "Try it with a test token", login: "Log in", signup: "Sign up" };

export default function SignIn({ onToken, notice }) {
  const [way, setWay] = useState("test");
  const [form, setForm] = useState({ email: "", password: "", name: "", ...EMPTY });
  const [pasted, setPasted] = useState("");
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    try {
      if (way === "test" && pasted.trim()) return onToken(pasted.trim());
      const answer =
        way === "test"
          ? await send("/api/eval/token", "POST", profileBody(form))
          : way === "login"
            ? await send("/api/auth/login", "POST", { email: form.email, password: form.password })
            : await send("/api/auth/signup", "POST", {
                email: form.email,
                password: form.password,
                name: form.name,
                ...profileBody(form),
              });
      onToken(answer.token);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <main className="signin">
      <header>
        <h1>Twiggy Genie</h1>
        <p>Tell Genie what you feel like eating. It finds dishes that fit your diet, allergens and
          budget, shows you the order, and places it only when you say yes.</p>
      </header>
      <form className="panel" onSubmit={submit}>
        {notice && <p className="warn">{notice}</p>}
        <div className="tabs" role="tablist">
          {Object.entries(WAYS).map(([k, label]) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={way === k}
              onClick={() => setWay(k)}
            >
              {label}
            </button>
          ))}
        </div>

        {way !== "test" && (
          <>
            <label>
              Email
              <input type="email" required value={form.email} onChange={set("email")} />
            </label>
            <label>
              Password
              <input
                type="password"
                required
                minLength={way === "signup" ? 8 : undefined}
                value={form.password}
                onChange={set("password")}
              />
            </label>
          </>
        )}
        {way === "signup" && (
          <label>
            Name (optional)
            <input value={form.name} onChange={set("name")} />
          </label>
        )}
        {way !== "login" && <ProfileFields value={form} onChange={setForm} />}
        {way === "test" && (
          <label>
            Or paste a token you already have
            <input value={pasted} onChange={(e) => setPasted(e.target.value)} />
          </label>
        )}

        {error && <p className="error">{error}</p>}
        <button type="submit">
          {way === "test" ? (pasted.trim() ? "Use this token" : "Get a test token") : WAYS[way]}
        </button>
      </form>
    </main>
  );
}
