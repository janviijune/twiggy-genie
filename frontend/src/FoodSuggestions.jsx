import { Check, Clock3, Plus, Utensils } from "lucide-react";
import dosa from "./food/dosa.webp";

const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const photos = import.meta.glob("./dish-photos/*.webp", { eager: true, query: "?url", import: "default" });

export { dosa as welcomePhoto };

function foodPhoto(name) {
  const dish = name.split(" (")[0].trim().toLowerCase().replace(/\s+/g, "-");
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
      <span className="added-details">
        <span>{quantity} × {money.format(item.price)}</span>
        <span className="food-time"><Clock3 size={13} /> {item.eta_minutes} min</span>
      </span>
      {photo && <span className="added-image-caption">Illustrative photo</span>}
    </figcaption>
  </figure>;
}

export function FoodSuggestions({ items, busy, onSelect, heading, quantities }) {
  return <section className="suggestion-list" aria-label={heading}>
    {heading && <h3 className="chat-suggestion-title">{heading}</h3>}
    <ul className="food-grid">
      {items.map((item) => <li key={item.dish_id}>
        <button className="food-card" type="button" disabled={busy || quantities?.[item.dish_id] >= 99} onClick={() => onSelect(item)} aria-label={`Add ${item.name} to cart`}>
          <DishPhoto src={foodPhoto(item.name)} />
          <span className="food-card-body">
            <strong>{item.name}</strong>
            <span className="food-restaurant">{item.restaurant_name}</span>
            {quantities?.[item.dish_id] > 0 && <span className="food-in-cart">{quantities[item.dish_id]} in cart</span>}
            <span className="food-card-meta">
              <span className="food-price">{money.format(item.price)}</span>
              <span className="food-time"><Clock3 size={13} /> {item.eta_minutes} min</span>
              {quantities ? <span className="menu-add"><Plus size={14} /> Add</span> : <Plus size={16} className="food-add" />}
            </span>
          </span>
        </button>
      </li>)}
    </ul>
    <p className="photo-caption">Illustrative food photos</p>
  </section>;
}
