import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AnimatePresence, motion, MotionConfig } from "motion/react";
import {
  ArrowLeft, ArrowUp, Check, ChevronDown, Clock3, Flame, Leaf, Minus, Plus, Settings2,
  ShoppingBag, Sparkles, Soup, Truck, Utensils, Wallet,
} from "lucide-react";
import { Auth, Brand, ProfileDialog, diets, label } from "./Account";
import { AddedDish, FoodCombinations, FoodSuggestions, welcomePhoto } from "./FoodSuggestions";
import { Menu } from "./Menu";
import { api, stream } from "./api";
import "./style.css";

const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const chips = [
  [Flame, "Spicy under ₹300", "Something spicy under 300 that arrives in 30 minutes"],
  [Flame, "Spicy and sweet", "Suggest a spicy and sweet pairing"],
  [Leaf, "Jain lunch", "Get me a light Jain lunch"],
  [Wallet, "Dinner under ₹350", "Find a vegetarian dinner under 350"],
];
const stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const stageNames = ["Placed", "Accepted", "Preparing", "On the way", "Delivered"];

function ToolCard({ tool }) {
  const [open, setOpen] = useState(false);
  const cart = tool.cart_summary;
  const cartDetail = cart && (cart.quantity === 0 ? "Your cart is empty."
    : `${cart.quantity} ${cart.quantity === 1 ? "item" : "items"} · Total ${money.format(cart.total)}`);
  const args = Object.entries(tool.args || {}).map(([key, value]) => `${label(key)}: ${value}`).join(" · ");
  const detail = tool.message || cartDetail || args;
  const Heading = detail ? "button" : "div";
  const control = detail ? { type: "button", "aria-expanded": open, onClick: () => setOpen(!open) } : {};

  return <div className="tool-card">
    <Heading className="tool-heading" {...control}>
      <span className="tool-icon"><Utensils size={14} /></span>
      <span>{label(tool.name[0].toUpperCase() + tool.name.slice(1))}</span>
      <small className={tool.status === "error" ? "tool-error" : ""}>{tool.status === "running" ? "Running…" : tool.status === "error" ? "Blocked" : "Done"}</small>
      {detail && <motion.span animate={{ rotate: open ? 180 : 0 }}><ChevronDown size={16} /></motion.span>}
    </Heading>
    <AnimatePresence initial={false}>
      {open && detail && <motion.div className="tool-detail" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}>
        {detail}
      </motion.div>}
    </AnimatePresence>
  </div>;
}

function Tracker({ order, restaurantNames }) {
  if (!order) return null;
  const index = stages.indexOf(order.status);
  const names = [...new Set(order.cart.items.map((item) => restaurantNames[item.restaurant_id]).filter(Boolean))];
  return <motion.section className="side-card tracker" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
    <h2><Truck size={20} /> Order tracker</h2>
    {names.length > 0 && <p className="muted">{names.join(" · ")}</p>}
    {order.status === "CANCELLED" ? <p className="muted">Order cancelled.</p> : <ol>
      {stageNames.map((stage, position) => <li key={stage} className={position <= index ? "reached" : ""} aria-current={position === index ? "step" : undefined}>
        <motion.span animate={{ scale: position === index ? 1.12 : 1 }}>{position <= index ? <Check size={12} /> : null}</motion.span>{stage}
      </li>)}
    </ol>}
  </motion.section>;
}

function CartPanel({ cart, profile, restaurantNames, busy, setQuantity, review }) {
  const budget = Number(profile.budget);
  const percent = budget > 0 ? Math.min(100, Math.round(cart.total / budget * 100)) : 0;
  return <section className="side-card cart-card">
    <h2><ShoppingBag size={19} /> Your cart <span className="cart-count">{cart.items.reduce((sum, item) => sum + item.quantity, 0)}</span></h2>
    {cart.items.length ? <ul className="cart-items">
      {cart.items.map((item) => <li key={item.dish_id}>
        <div>
          <strong>{item.name}</strong>
          {restaurantNames[item.restaurant_id] && <p className="muted">{restaurantNames[item.restaurant_id]}</p>}
          <p>{money.format(item.line_total)}</p>
        </div>
        <div className="quantity">
          <button aria-label={`Remove one ${item.name}`} disabled={busy} onClick={() => setQuantity(item, item.quantity - 1)}><Minus size={14} /></button>
          <span>{item.quantity}</span>
          <button aria-label={`Add one ${item.name}`} disabled={busy || item.quantity >= 99} onClick={() => setQuantity(item, item.quantity + 1)}><Plus size={14} /></button>
        </div>
      </li>)}
    </ul> : <div className="empty-cart"><span><Soup size={25} /></span><p>Your cart is empty</p><small>Browse the menu or ask Genie for ideas.</small></div>}
    <div className="budget">
      <div><span>Budget</span><strong>{money.format(cart.total)} / {money.format(budget)}</strong></div>
      <progress max="100" value={percent} aria-label="Budget used" className={cart.total > budget ? "above-budget" : ""} />
    </div>
    {cart.items.length > 0 && <button className="primary review-button" disabled={busy} onClick={review}>Review cart</button>}
  </section>;
}

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem("twiggy-token") || "");
  const [profile, setProfile] = useState(null);
  const [cart, setCart] = useState({ items: [], total: 0 });
  const [starterSuggestions, setStarterSuggestions] = useState(null);
  const [suggestionsError, setSuggestionsError] = useState(false);
  const [suggestionsRetry, setSuggestionsRetry] = useState(0);
  const [preview, setPreview] = useState(null);
  const [order, setOrder] = useState(null);
  const [restaurantNames, setRestaurantNames] = useState({});
  const [mode, setMode] = useState("guided");
  const [entries, setEntries] = useState([]);
  const [replies, setReplies] = useState([]);
  const [text, setText] = useState("");
  const [partial, setPartial] = useState("");
  const [error, setError] = useState("");
  const [cartError, setCartError] = useState("");
  const [cartNotice, setCartNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [genieOpen, setGenieOpen] = useState(false);
  const genie = useRef(null);
  const messages = useRef(null);
  const sidebar = useRef(null);
  const input = useRef(null);
  const busyRef = useRef(false);
  const restaurantIds = new Set([
    ...cart.items,
    ...(preview?.cart.items ?? []),
    ...(order?.cart.items ?? []),
  ].map((item) => item.restaurant_id));
  const restaurantQuery = new URLSearchParams([...restaurantIds].sort().map((id) => ["ids", id])).toString();

  function useToken(value) {
    if (value) sessionStorage.setItem("twiggy-token", value);
    else sessionStorage.removeItem("twiggy-token");
    setProfile(null);
    setStarterSuggestions(null);
    setSuggestionsError(false);
    setEntries([]);
    setReplies([]);
    setText("");
    setError("");
    setCartError("");
    setCartNotice("");
    setProfileOpen(false);
    setToken(value);
  }

  useEffect(() => {
    if (!token) return;
    let active = true;
    Promise.all([api("/api/profile", { token }), api("/api/cart", { token }), api("/api/genie/state", { token })])
      .then(([who, bag, state]) => {
        if (!active) return;
        setProfile(who);
        setCart(bag);
        setPreview(state.preview);
        setOrder(state.order);
        setMode(state.mode);
      }).catch((failure) => {
        if (active) setError(failure.message);
      });
    return () => { active = false; };
  }, [token]);

  useEffect(() => {
    if (!token || !restaurantQuery) return;
    let active = true;
    api(`/api/restaurants/names?${restaurantQuery}`, { token }).then((names) => {
      if (active) setRestaurantNames((current) => ({ ...current, ...names }));
    }).catch(() => {
      // Checkout stays usable if the catalog labels are temporarily unavailable.
    });
    return () => { active = false; };
  }, [token, restaurantQuery]);

  useEffect(() => {
    if (!token || !profile || !genieOpen || entries.length) return;
    let active = true;
    setStarterSuggestions(null);
    setSuggestionsError(false);
    api("/api/genie/suggestions", { token }).then(({ items }) => {
      if (active) setStarterSuggestions(items);
    }).catch(() => {
      if (active) setSuggestionsError(true);
    });
    return () => { active = false; };
  }, [token, profile, genieOpen, entries.length, suggestionsRetry]);

  useEffect(() => {
    if (!token || !order?.order_id) return;
    const controller = new AbortController();
    stream(`/api/orders/${order.order_id}/events`, {
      token, signal: controller.signal, onEvent: (_, snapshot) => setOrder(snapshot),
    }).catch(() => {
      if (!controller.signal.aborted) setCartError("Live tracking paused. Refresh to reconnect.");
    });
    return () => controller.abort();
  }, [token, order?.order_id]);

  useEffect(() => {
    if (genieOpen && (entries.length || preview)) {
      messages.current.scrollTop = messages.current.scrollHeight;
    }
  }, [genieOpen, entries, preview, busy]);

  function openGenie() {
    genie.current.showModal();
    setGenieOpen(true);
  }

  function addEntry(role, content) {
    setEntries((current) => [...current, { id: crypto.randomUUID(), role, ...content }]);
  }

  async function send(body, shownText = body.text) {
    if (busyRef.current || (body.action === "message" && !body.text?.trim())) return;
    busyRef.current = true;
    setBusy(true);
    setError("");
    setReplies([]);
    if (shownText) addEntry("user", { text: shownText });
    setText("");
    let suggestions;
    let combinations;
    const activityId = crypto.randomUUID();
    try {
      await stream("/api/genie/chat", {
        token, body,
        onEvent(event, data) {
          if (event === "cart") setCart(data);
          if (event === "preview") setPreview(data);
          if (event === "preview_cleared") setPreview(null);
          if (event === "order") {
            setOrder(data);
            if (data.status === "PLACED") setCart({ items: [], total: 0 });
          }
          if (event === "partial") setPartial(data.text);
          if (event === "message") {
            setPartial("");
            addEntry("genie", data);
            if (suggestions) addEntry("suggestions", suggestions);
            if (combinations) addEntry("combinations", combinations);
          }
          if (event === "suggestions") suggestions = data;
          if (event === "combinations") combinations = data;
          if (event === "replies") setReplies(data.items);
          if (event === "dish_added") addEntry("dish-added", data);
          if (event === "error") setError(data.message);
          if (event === "done" && data.mode !== "guided") setMode(data.mode);
          if (event === "tool") setEntries((current) => {
            const activity = current.find((entry) => entry.id === activityId);
            if (!activity) return [...current, { id: activityId, role: "activity", tools: [data] }];
            const tools = [...activity.tools];
            if (data.status === "running") tools.push(data);
            else {
              const index = tools.findLastIndex((tool) => tool.name === data.name && tool.status === "running");
              if (index >= 0) tools[index] = { ...tools[index], ...data };
            }
            return current.map((entry) => entry.id === activityId ? { ...entry, tools } : entry);
          });
        },
      });
    } catch (failure) {
      setError(failure.message);
    } finally {
      busyRef.current = false;
      setBusy(false);
      setPartial("");
      if (body.action === "message" && genie.current?.open) input.current?.focus({ preventScroll: true });
    }
  }

  async function setQuantity(item, quantity) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setCartError("");
    setCartNotice("");
    try {
      setCart(await api(`/api/cart/items/${item.dish_id}`, { token, method: "PUT", body: { quantity } }));
      setPreview(null);
      setCartNotice(quantity ? `${item.name}, ${quantity} in cart.` : `${item.name} removed from cart.`);
    } catch (failure) {
      setCartError(failure.message);
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  function sendText(message) {
    send({ action: "message", text: message, approval_step: preview?.approval_step });
  }

  function pickSuggestion(item, starter = false) {
    send({
      action: starter ? "select_starter" : "select_suggestion",
      dish_id: item.dish_id,
    }, `Add ${item.name} to my cart`);
  }

  function addFromMenu(item) {
    const quantity = cart.items.find((line) => line.dish_id === item.dish_id)?.quantity ?? 0;
    if (quantity < 99) setQuantity(item, quantity + 1);
  }

  if (!token) return <Auth onToken={useToken} />;
  if (!profile) return <main className="loading-page"><Brand /><p role={error ? "alert" : "status"}>{error || "Opening your kitchen…"}</p>{error && <button className="primary" onClick={() => useToken("")}>Back to sign in</button>}</main>;

  const cartCount = cart.items.reduce((sum, item) => sum + item.quantity, 0);
  return <div className="app-shell">
    <header className="topbar"><a href="#home-menu" aria-label="Twiggy Genie home"><Brand /></a><div className="top-actions">
      <button type="button" className="profile-button cart-jump" aria-label={`Cart & tracking, ${cartCount} ${cartCount === 1 ? "item" : "items"}`} onClick={() => {
        sidebar.current.focus({ preventScroll: true });
        sidebar.current.scrollIntoView({ block: "start" });
      }}><ShoppingBag size={17} /><span>Cart</span><strong>{cartCount}</strong></button>
      <button className="profile-button" aria-label="Profile" onClick={() => setProfileOpen(true)}><Settings2 size={17} /><span>Profile</span></button>
    </div></header>
    <div className="workspace">
      <Menu token={token} profile={profile} cart={cart} busy={busy} onAdd={addFromMenu} />
      <aside className="sidebar" ref={sidebar} tabIndex={-1} aria-label="Cart and tracking">
        <section className="side-card preferences"><h2><Leaf size={19} /> Food preferences</h2>
          <div className="tag-row"><span className="pill mint">{diets[profile.diet]}</span>
            {profile.allergens.map((item) => <span className="pill peach" key={item}>No {label(item)}</span>)}
          </div>
        </section>
        <CartPanel cart={cart} profile={profile} restaurantNames={restaurantNames} busy={busy} setQuantity={setQuantity} review={() => {
          openGenie();
          send({ action: "review" }, "Review my cart");
        }} />
        <Tracker order={order} restaurantNames={restaurantNames} />
      </aside>
    </div>
    <p className="sr-only" role="status">{cartNotice}</p>
    {cartError && <div className="menu-alert"><p role="alert">{cartError}</p><button className="text-button" onClick={() => setCartError("")}>Dismiss</button></div>}
    <button type="button" className="genie-launcher" aria-label="Open Genie" title="Open Genie" aria-haspopup="dialog" aria-expanded={genieOpen} onClick={openGenie}><Sparkles size={25} /></button>
    <dialog ref={genie} className="chat-panel" aria-labelledby="genie-title" onClose={() => setGenieOpen(false)}>
        <div className="chat-heading">
          <button type="button" className="genie-back" onClick={() => genie.current.close()}><ArrowLeft size={18} /> Back</button>
          <span className="genie-icon"><Sparkles size={20} /></span><div><h2 id="genie-title">Genie</h2><p>{mode === "gemini" ? "Gemini ordering" : "Guided ordering"}</p></div>
        </div>
        <div ref={messages} className="messages" role="log" aria-live="polite">
          {entries.length === 0 && <div className="starter">
            <div className="starter-hero">
              <div className="starter-copy">
                <h2>What are you <em>craving?</em></h2>
                <p>Tell Genie what sounds good.</p>
              </div>
              <div className="starter-visual" aria-hidden="true">
                <img src={welcomePhoto} alt="" width="240" height="150" />
                <Sparkles size={22} strokeWidth={1.6} />
              </div>
              <div className="prompt-chips">{chips.map(([Icon, title, prompt]) => <button key={title} disabled={busy} onClick={() => sendText(prompt)}><Icon size={17} />{title}</button>)}</div>
            </div>
            <section className="starter-suggestions" aria-labelledby="starter-suggestions-title">
              <div className="suggestion-heading">
                <h3 id="starter-suggestions-title">Suggested for you</h3>
                <button type="button" className="text-button" disabled={busy} onClick={() => sendText("Suggest some dishes")}>Ask Genie</button>
              </div>
              {suggestionsError
                ? <p>Couldn’t load dishes. <button type="button" className="text-button" onClick={() => setSuggestionsRetry((count) => count + 1)}>Try again</button></p>
                : starterSuggestions === null ? <p role="status">Finding dishes for you…</p>
                : starterSuggestions.length ? <FoodSuggestions items={starterSuggestions} busy={busy} onSelect={(item) => pickSuggestion(item, true)} />
                : <p>No dishes fit your remaining budget and preferences.</p>}
            </section>
          </div>}
          {entries.map((entry) => <motion.div key={entry.id} className={`entry ${entry.role}`} initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }}>
            {entry.role === "activity" && <details className="genie-activity">
              <summary>Genie’s activity</summary>
              {entry.tools.map((tool, index) => <ToolCard key={`${tool.name}-${index}`} tool={tool} />)}
            </details>}
            {entry.role === "suggestions" && <FoodSuggestions heading="Genie’s picks" items={entry.items} busy={busy} onSelect={pickSuggestion} />}
            {entry.role === "combinations" && <FoodCombinations items={entry.items} warning={entry.warning} busy={busy}
              onSelect={(combo) => send({ action: "select_combo", combo_id: combo.combo_id }, "Add this pairing")}
              onSwap={(combo, slot) => send({ action: "swap_combo", combo_id: combo.combo_id, slot }, `Swap ${combo.items[slot].name}`)} />}
            {entry.role === "dish-added" && <AddedDish item={entry.item} quantity={entry.quantity} />}
            {(entry.role === "user" || entry.role === "genie") && <p>{entry.text}</p>}
          </motion.div>)}
          <AnimatePresence>
            {preview && <motion.section className="preview" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <div className="preview-title"><h3>{preview.approval_step === 2 ? "Confirm again" : "Order preview"}</h3><strong>{money.format(preview.cart.total)}</strong></div>
              <ul>{preview.cart.items.map((item) => <li key={item.dish_id}>
                {item.quantity} × {item.name}
                {restaurantNames[item.restaurant_id] && <span className="muted"> · {restaurantNames[item.restaurant_id]}</span>}
              </li>)}</ul>
              {preview.cart.eta_minutes && <p><Clock3 size={15} /> About {preview.cart.eta_minutes} min{preview.cart.eta_uses_city_center ? " from city centre estimate" : ""}</p>}
              {preview.above_budget && <p className="budget-note">Above your default budget</p>}
              <div className="preview-actions">
                <button disabled={busy} className="primary" onClick={() => send({ action: "confirm", confirmation_id: preview.confirmation_id, approval_step: preview.approval_step }, preview.approval_step === 2 ? "Confirm again" : "Confirm order")}><Check size={17} />{preview.approval_step === 2 ? "Confirm again" : "Confirm"}</button>
                <button disabled={busy} className="text-button" onClick={() => send({ action: "decline" }, "Not now")}>Not now</button>
              </div>
            </motion.section>}
          </AnimatePresence>
          {busy && <p className="working" role="status"><Sparkles size={15} /> {partial || "Working on it…"}</p>}
          {!busy && replies.length > 0 && <div className="prompt-chips follow-up-chips" aria-label="Suggested replies">
            {replies.map((reply) => <button type="button" key={reply} onClick={() => sendText(reply)}><Sparkles size={15} />{reply}</button>)}
          </div>}
        </div>
        <div className="composer-area">
          {error && <p className="error" role="alert">{error}</p>}
          <div className="composer-row">
            <form onSubmit={(event) => { event.preventDefault(); sendText(text); }}>
              <input ref={input} value={text} onChange={(event) => setText(event.target.value)} placeholder="Ask for something delicious…" aria-label="Message Genie" maxLength={600} />
              <button className="send-button" disabled={busy || !text.trim()} aria-label="Send message"><ArrowUp size={21} /></button>
            </form>
            <button type="button" className="icon-button minimize-genie" aria-label="Minimize Genie" title="Minimize Genie" onClick={() => genie.current.close()}><ChevronDown size={22} /></button>
          </div>
        </div>
    </dialog>
    {profileOpen && <ProfileDialog profile={profile} token={token} close={() => setProfileOpen(false)} onProfile={(updated) => { setProfile(updated); setPreview(null); }} signOut={() => useToken("")} />}
  </div>;
}

createRoot(document.getElementById("root")).render(<MotionConfig reducedMotion="user"><App /></MotionConfig>);
