import { useState } from "react";
import { ArrowUpRight, ChefHat, ShieldCheck, Sparkles, X } from "lucide-react";
import { api } from "./api";
import { welcomePhoto } from "./FoodSuggestions";

export const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
export const diets = { veg: "Vegetarian", jain: "Jain", eggetarian: "Eggetarian", nonveg: "Non-vegetarian" };
const allergens = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];
const defaults = { city: "Bengaluru", diet: "veg", allergens: [], budget: 500, address: "" };
export const label = (value) => value.replaceAll("_", " ");

export function Brand() {
  return <div className="brand"><span className="brand-icon"><ChefHat size={21} /></span>Twiggy <span>Genie</span></div>;
}

function ProfileFields({ form, setForm }) {
  const selected = form.allergens;
  function change(event) {
    const { name, value } = event.target;
    setForm((current) => ({ ...current, [name]: value }));
  }

  return <>
    <div className="form-grid">
      <label>City<select name="city" value={form.city} onChange={change}>{cities.map((city) => <option key={city}>{city}</option>)}</select></label>
      <label>Diet<select name="diet" value={form.diet} onChange={change}>{Object.entries(diets).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
    </div>
    <label>Delivery address<input name="address" value={form.address || ""} onChange={change} placeholder="Street and neighborhood" required /></label>
    <label>Default budget (₹)<input name="budget" type="number" min="0" step="0.01" value={form.budget} onChange={change} required /></label>
    <fieldset><legend>Allergens to avoid</legend><div className="tag-row">
      {allergens.map((item) => <button key={item} type="button" className={selected.includes(item) ? "pill active" : "pill"}
        aria-pressed={selected.includes(item)} onClick={() => setForm({ ...form, allergens: selected.includes(item) ? selected.filter((entry) => entry !== item) : [...selected, item] })}>{label(item)}</button>)}
    </div></fieldset>
  </>;
}

export function Auth({ onToken }) {
  const [signup, setSignup] = useState(false);
  const [form, setForm] = useState(defaults);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function logIn(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const credentials = { email: fields.get("email"), password: fields.get("password") };
    const body = signup ? { ...form, budget: Number(form.budget), ...credentials } : credentials;
    await submit(signup ? "/api/auth/signup" : "/api/auth/login", body);
  }

  async function submit(path, body) {
    setError("");
    setPending(true);
    try {
      onToken((await api(path, { body })).token);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setPending(false);
    }
  }

  return <main className="welcome">
    <section className="welcome-visual">
      <Brand />
      <div className="welcome-photo">
        <img src={welcomePhoto} alt="Golden dosa with chutney and sambar" width="880" height="660" />
      </div>
      <div className="welcome-copy"><div className="welcome-spark"><Sparkles size={36} /></div>
        <h1>Good food.<br />Just ask.</h1>
        <p>Find dishes for your diet, cravings, and budget, then review your cart before ordering.</p>
        <div className="welcome-safe"><ShieldCheck size={18} /> Your diet and allergens guide every order.</div>
      </div>
    </section>
    <section className="login-panel">
      <div className="login-card">
        <h2>{signup ? "Create your account" : "Welcome back"}</h2>
        <form onSubmit={logIn}>
          <label>Email<input name="email" type="email" required autoComplete="email" placeholder="you@example.com" /></label>
          <label>Password<input name="password" type="password" minLength={signup ? 8 : 1} required autoComplete={signup ? "new-password" : "current-password"} /></label>
          {signup && <ProfileFields form={form} setForm={setForm} />}
          {error && <p role="alert" className="error">{error}</p>}
          <button className="primary" disabled={pending}>{pending ? "Please wait…" : signup ? "Create account" : "Sign in"}</button>
        </form>
        <button className="text-button" onClick={() => { setSignup(!signup); setError(""); }}>{signup ? "Already have an account? Sign in" : "New here? Create an account"}</button>
        <button className="demo-button" disabled={pending} onClick={() => submit("/api/eval/token", {
          diet: "veg", city: "Bengaluru", allergens: ["peanut"], budget: 500,
        })}>Try a demo <ArrowUpRight size={17} /></button>
      </div>
    </section>
  </main>;
}

export function ProfileDialog({ profile, token, close, onProfile, signOut }) {
  const [form, setForm] = useState(profile);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function save(event) {
    event.preventDefault();
    setPending(true);
    try {
      onProfile(await api("/api/profile", { token, method: "PUT", body: { ...form, budget: Number(form.budget) } }));
      close();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setPending(false);
    }
  }

  return <div className="modal-cover" onClick={close}>
    <section className="modal" role="dialog" aria-modal="true" aria-labelledby="profile-title" onClick={(e) => e.stopPropagation()}>
      <div className="modal-heading"><h2 id="profile-title">Your profile</h2><button aria-label="Close profile" className="icon-button" onClick={close}><X size={20} /></button></div>
      <form onSubmit={save}>
        <ProfileFields form={form} setForm={setForm} />
        {error && <p role="alert" className="error">{error}</p>}
        <div className="modal-actions"><button className="text-button" type="button" onClick={signOut}>Sign out</button><button className="primary" disabled={pending}>{pending ? "Saving…" : "Save profile"}</button></div>
      </form>
    </section>
  </div>;
}
