import { Check, Clock3, Plus } from "lucide-react";
import dosa from "./food/dosa.webp";
import curry from "./food/curry.webp";
import rice from "./food/rice.webp";
import sweets from "./food/sweets.webp";
import upma from "./food/upma.webp";
import panipuri from "./food/panipuri.webp";
import custard from "./food/custard.webp";
import paneer from "./food/paneer.webp";

const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });

export { dosa as welcomePhoto };

function foodPhoto({ name, cuisine }) {
  const dish = name.toLowerCase();
  if (dish.includes("upma")) return upma;
  if (/pani puri|golgappa/.test(dish)) return panipuri;
  if (dish.includes("custard")) return custard;
  if (/paneer.*(?:masala|makhani)|(?:butter|kadai) paneer/.test(dish)) return paneer;
  if (/dosa|idli|uttapam|vada/.test(dish)) return dosa;
  if (cuisine === "Desserts" || /jamun|halwa|jalebi|kheer|kulfi/.test(dish)) return sweets;
  if (/biryani|rice|pulao/.test(dish)) return rice;
  return curry;
}

export function AddedDish({ item, quantity }) {
  return <figure className="added-dish" aria-label="Dish added to cart">
    <img src={foodPhoto(item)} alt="" loading="lazy" decoding="async" width="240" height="160" />
    <figcaption className="added-dish-copy">
      <span className="added-state"><Check size={14} /> Added to your cart</span>
      <strong>{item.name}</strong>
      <span className="food-restaurant">{item.restaurant_name}</span>
      <span className="added-details">
        <span>{quantity} × {money.format(item.price)}</span>
        <span className="food-time"><Clock3 size={13} /> {item.eta_minutes} min</span>
      </span>
      <span className="added-image-caption">Illustrative photo</span>
    </figcaption>
  </figure>;
}

export function FoodSuggestions({ items, busy, onSelect, heading, quantities }) {
  return <section className="suggestion-list" aria-label={heading}>
    {heading && <h3 className="chat-suggestion-title">{heading}</h3>}
    <ul className="food-grid">
      {items.map((item) => <li key={item.dish_id}>
        <button className="food-card" type="button" disabled={busy || quantities?.[item.dish_id] >= 99} onClick={() => onSelect(item)} aria-label={`Add ${item.name} to cart`}>
          <img src={foodPhoto(item)} alt="" loading="lazy" decoding="async" width="320" height="180" />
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
