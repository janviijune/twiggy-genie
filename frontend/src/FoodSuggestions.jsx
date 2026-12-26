import { useState } from "react";
import { Check, Clock3, Plus, Utensils } from "lucide-react";
import dosa from "./food/dosa.webp";

const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const photos = import.meta.glob("./dish-photos/*.webp", { eager: true, query: "?url", import: "default" });

export { dosa as welcomePhoto };

export function dishName(name) {
  return name.split(" (")[0].trim();
}

function foodPhoto(name) {
  const dish = dishName(name).toLowerCase().replace(/\s+/g, "-");
  return photos[`./dish-photos/${dish}.webp`];
}

function DishPhoto({ src }) {
  return src
    ? <img src={src} alt="" loading="lazy" decoding="async" width="420" height="277" />
    : <span className="food-photo-empty" aria-hidden="true"><Utensils size={24} /></span>;
}

export function AddedDish({ item, quantity }) {
  const photo = foodPhoto(item.name);
  return <figure className="added-dish" aria-label="Dish added to cart">
    <DishPhoto src={photo} />
    <figcaption className="added-dish-copy">
      <span className="added-state"><Check size={14} /> Added to your cart</span>
      <strong>{item.name}</strong>
      <span className="food-restaurant">{item.restaurant_name}</span>
            {item.reason && <span className="food-restaurant">{item.description} · {item.reason}</span>}
            {item.warning && <span className="food-restaurant">{item.warning}</span>}
      <span className="added-details">
        <span>{quantity} × {money.format(item.price)}</span>
        <span className="food-time"><Clock3 size={13} /> {item.eta_minutes} min</span>
      </span>
      {photo && <span className="added-image-caption">Illustrative photo</span>}
    </figcaption>
  </figure>;
}

function FoodCard({ variants, busy, onSelect, quantities }) {
  const [selected, setSelected] = useState(variants[0].dish_id);
  const item = variants.find((variant) => variant.dish_id === selected) ?? variants[0];
  const groupName = dishName(item.name);
  const multiple = variants.length > 1;
  return <li className={multiple ? "menu-variant-card" : undefined}>
    <button className="food-card" type="button" disabled={busy || quantities?.[item.dish_id] >= 99} onClick={() => onSelect(item)} aria-label={`Add ${item.name} to cart`}>
      <DishPhoto src={foodPhoto(item.name)} />
      <span className="food-card-body">
        <strong>{multiple ? groupName : item.name}</strong>
        <span className="food-restaurant">{item.restaurant_name}</span>
        {quantities?.[item.dish_id] > 0 && <span className="food-in-cart">{quantities[item.dish_id]} in cart</span>}
        <span className="food-card-meta">
          <span className="food-price">{money.format(item.price)}</span>
          <span className="food-time"><Clock3 size={13} /> {item.eta_minutes} min</span>
          {quantities ? <span className="menu-add"><Plus size={14} /> Add</span> : <Plus size={16} className="food-add" />}
        </span>
      </span>
    </button>
    {multiple && <select className="dish-variant" aria-label={`Version of ${groupName}`} value={item.dish_id} onChange={(event) => setSelected(event.target.value)}>
      {variants.map((variant) => <option key={variant.dish_id} value={variant.dish_id}>
        {variant.name.slice(groupName.length).trim().replace(/[()]/g, "") || "Standard"} · {money.format(variant.price)} · {variant.eta_minutes} min
      </option>)}
    </select>}
  </li>;
}

export function FoodSuggestions({ items, groups, busy, onSelect, heading, quantities }) {
  const cards = groups ?? items.map((item) => [item]);
  return <section className="suggestion-list" aria-label={heading}>
    {heading && <h3 className="chat-suggestion-title">{heading}</h3>}
    <ul className="food-grid">
      {cards.map((variants) => <FoodCard key={groups ? dishName(variants[0].name) : variants[0].dish_id} variants={variants} busy={busy} onSelect={onSelect} quantities={quantities} />)}
    </ul>
    <p className="photo-caption">Illustrative food photos</p>
  </section>;
}

export function FoodCombinations({ items, warning, busy, onSelect, onSwap }) {
  return <section className="combination-list" aria-label="Genie’s pairings">
    <h3 className="chat-suggestion-title">Genie’s pairings</h3>
    {warning && <span className="food-restaurant">{warning}</span>}
    {items.map((combo) => <article className="combination-card" key={combo.combo_id}>
      <ul className="combination-items">
        {combo.items.map((item, slot) => <li key={item.dish_id}>
          <DishPhoto src={foodPhoto(item.name)} />
          <strong>{item.name}</strong>
          <span className="food-restaurant">{item.category} · {item.restaurant_name}</span>
          <span className="food-restaurant">{item.description}</span>
          <span className="food-restaurant">{money.format(item.price)} · {item.reason}</span>
          {item.warning && <span className="food-restaurant">{item.warning}</span>}
          <button type="button" className="text-button" disabled={busy} onClick={() => onSwap(combo, slot)} aria-label={`Swap ${item.name}`}>Swap this dish</button>
        </li>)}
      </ul>
      <button type="button" className="primary" disabled={busy} onClick={() => onSelect(combo)} aria-label={`Add pairing with ${combo.items[0].name} and ${combo.items[1].name}`}>
        Add both · {money.format(combo.total)}
      </button>
      <span className="food-restaurant"> About {combo.eta_minutes} min</span>
    </article>)}
  </section>;
}
