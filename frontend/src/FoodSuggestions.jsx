import { Clock3, Plus } from "lucide-react";
import dosa from "./food/dosa.webp";
import curry from "./food/curry.webp";
import rice from "./food/rice.webp";
import sweets from "./food/sweets.webp";

const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });

export { dosa as welcomePhoto };

function foodPhoto({ name, cuisine }) {
  const dish = name.toLowerCase();
  if (/dosa|idli|uttapam|upma|vada/.test(dish)) return dosa;
  if (cuisine === "Desserts" || /jamun|halwa|jalebi|kheer|kulfi/.test(dish)) return sweets;
  if (/biryani|rice|pulao/.test(dish)) return rice;
  return curry;
}

export function FoodSuggestions({ items, busy, onSelect }) {
  return <div className="suggestion-list">
    <ul className="food-grid">
      {items.map((item) => <li key={item.dish_id}>
        <button className="food-card" type="button" disabled={busy} onClick={() => onSelect(item)} aria-label={`Add ${item.name} to cart`}>
          <img src={foodPhoto(item)} alt="" loading="lazy" decoding="async" width="320" height="180" />
          <span className="food-card-body">
            <strong>{item.name}</strong>
            <span className="food-restaurant">{item.restaurant_name}</span>
            <span className="food-card-meta">
              <span className="food-price">{money.format(item.price)}</span>
              <span className="food-time"><Clock3 size={13} /> {item.eta_minutes} min</span>
              <Plus size={16} className="food-add" />
            </span>
          </span>
        </button>
      </li>)}
    </ul>
    <p className="photo-caption">Illustrative food photos</p>
  </div>;
}
