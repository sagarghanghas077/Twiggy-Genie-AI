import { useState } from "react";
import { send } from "./api.js";
import { Mark, Plate } from "./Art.jsx";
import { EMPTY, ProfileFields, profileBody } from "./Profile.jsx";

const WAYS = { test: "Test token", login: "Log in", signup: "Sign up" };

export default function SignIn({ onToken, notice }) {
  const [way, setWay] = useState("test");
  const [form, setForm] = useState({ email: "", password: "", name: "", ...EMPTY });
  const [pasted, setPasted] = useState("");
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    if (way === "test" && pasted.trim()) return onToken(pasted.trim()); // a pasted token wins
    try {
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
  const usePasted = () => pasted.trim() && onToken(pasted.trim());

  const credentials = (
    <div className="two">
      <label className="fld">
        <span className="lab">Email</span>
        <input className="inp" type="email" required autoComplete="email" value={form.email} onChange={set("email")} />
      </label>
      <label className="fld">
        <span className="lab">Password</span>
        <input
          className="inp"
          type="password"
          required
          autoComplete={way === "signup" ? "new-password" : "current-password"}
          minLength={way === "signup" ? 8 : undefined}
          value={form.password}
          onChange={set("password")}
        />
      </label>
    </div>
  );

  return (
    <main className="sign">
      <div className="hero">
        <Mark size={38} />
        <h1>Twiggy Genie</h1>
        <p>
          Tell Genie what you feel like eating. It finds dishes that fit your diet, allergens and
          budget, shows you the order, and places it only when you say yes.
        </p>
        <Plate />
      </div>
      <div className="form">
        <form onSubmit={submit}>
          <div className="brand mb">
            <Mark size={32} />
            Twiggy Genie
          </div>
          {(notice || error) && (
            <p className="note err" role="alert">
              {error || notice}
            </p>
          )}
          <div className="tabs" role="tablist">
            {Object.entries(WAYS).map(([k, label]) => (
              <button
                key={k}
                type="button"
                role="tab"
                aria-selected={way === k}
                onClick={() => {
                  setWay(k);
                  setError("");
                }}
              >
                {label}
              </button>
            ))}
          </div>

          {way !== "test" && credentials}
          {way === "signup" && (
            <label className="fld">
              <span className="lab">
                Name <i>(optional)</i>
              </span>
              <input className="inp" autoComplete="name" value={form.name} onChange={set("name")} />
            </label>
          )}
          {way !== "login" && <ProfileFields value={form} onChange={setForm} />}
          <button type="submit" className="btn w">
            {way !== "test" ? WAYS[way] : pasted.trim() ? "Use the pasted token" : "Get a test token"}
          </button>
          {way === "test" && (
            <>
              <div className="or">or</div>
              <label className="lab" htmlFor="paste">
                Paste a token you already have
              </label>
              <div className="row">
                <input
                  id="paste"
                  className="inp"
                  autoComplete="off"
                  value={pasted}
                  onChange={(e) => setPasted(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault(); // Enter here uses the token, not a new one
                      usePasted();
                    }
                  }}
                />
                <button type="button" className="btn q s" onClick={usePasted}>
                  Use this token
                </button>
              </div>
            </>
          )}
        </form>
      </div>
    </main>
  );
}
