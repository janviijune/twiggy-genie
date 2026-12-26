import { useEffect, useState } from "react";
import { ChevronDown, MapPin, Search, Star } from "lucide-react";
import { FoodSuggestions, dishName, welcomePhoto } from "./FoodSuggestions";
import { api } from "./api";

function RestaurantMenu({ restaurant, dishes, busy, onAdd, quantities }) {
  const [expanded, setExpanded] = useState(false);
  const byName = new Map();
  for (const dish of dishes) {
    const name = dishName(dish.name);
    if (!byName.has(name)) byName.set(name, []);
    byName.get(name).push(dish);
  }
  const groups = [...byName.values()].map((variants) => variants.sort((left, right) => left.price - right.price));
  const visible = expanded ? groups : groups.slice(0, 3);
  return <section className="restaurant-menu">
    <div className="restaurant-heading">
      <div><h3>{restaurant.name}</h3><p>{restaurant.cuisine}</p></div>
      <span className="restaurant-rating" aria-label={`Rating ${restaurant.rating} out of 5`}><Star size={15} />{restaurant.rating.toFixed(1)}</span>
    </div>
    <FoodSuggestions groups={visible} busy={busy} onSelect={onAdd} quantities={quantities} />
    {groups.length > 3 && <button className="text-button restaurant-expand" type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
      {expanded ? "Show fewer dishes" : `See all ${groups.length} dishes`} <ChevronDown size={16} />
    </button>}
  </section>;
}

export function Menu({ token, profile, cart, busy, onAdd }) {
  const [menus, setMenus] = useState(null);
  const [failure, setFailure] = useState(false);
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState("");
  const [cuisine, setCuisine] = useState("");

  useEffect(() => {
    let active = true;
    setMenus(null);
    setFailure(false);
    api("/api/restaurants/search?limit=30", { token }).then(({ restaurants }) => {
      if (active) setMenus(restaurants);
    }).catch(() => {
      if (active) setFailure(true);
    });
    return () => { active = false; };
  }, [token, profile, retry]);

  const cuisines = [...new Set((menus ?? []).map(({ restaurant }) => restaurant.cuisine))].sort();
  const selectedCuisine = cuisines.includes(cuisine) ? cuisine : "";
  const words = query.trim().toLowerCase().split(/\s+/);
  const visibleMenus = (menus ?? []).filter(({ restaurant }) => !selectedCuisine || restaurant.cuisine === selectedCuisine).map(({ restaurant, dishes }) => ({
    restaurant,
    dishes: dishes.filter((dish) => {
      const searchable = `${dish.name} ${restaurant.name} ${restaurant.cuisine}`.toLowerCase();
      return words.every((word) => searchable.includes(word));
    }).map((dish) => ({ ...dish, dish_id: dish.id, restaurant_name: restaurant.name, cuisine: restaurant.cuisine })),
  })).filter(({ dishes }) => dishes.length > 0);
  const quantities = Object.fromEntries(cart.items.map((item) => [item.dish_id, item.quantity]));

  return <main className="menu-home" id="home-menu">
    <div className="menu-hero">
      <div>
        <p className="menu-location"><MapPin size={16} /> {profile.city}</p>
        <h1>What are you <em>craving?</em></h1>
        <p>Browse local menus and add your favourites to the cart.</p>
      </div>
      <img src={welcomePhoto} alt="" width="420" height="230" />
    </div>
    <section className="menu-browser" aria-labelledby="menu-heading">
      <div className="menu-heading"><h2 id="menu-heading">Explore the menu</h2><p>Filtered for your diet and allergens.</p></div>
      <div className="menu-filters">
        <label className="menu-search"><Search size={19} /><input type="search" aria-label="Search menus" placeholder="Search dishes or restaurants" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <select aria-label="Cuisine" value={selectedCuisine} onChange={(event) => setCuisine(event.target.value)}>
          <option value="">All cuisines</option>
          {cuisines.map((option) => <option key={option}>{option}</option>)}
        </select>
      </div>
      {failure ? <p className="menu-state" role="alert">Couldn’t load the menu. <button className="text-button" onClick={() => setRetry((count) => count + 1)}>Try again</button></p>
        : menus === null ? <p className="menu-state" role="status">Finding nearby dishes…</p>
        : visibleMenus.length === 0 ? <p className="menu-state">No dishes match your search and preferences.</p>
        : <div className="restaurant-list">{visibleMenus.map(({ restaurant, dishes }) => (
          <RestaurantMenu key={restaurant.id} restaurant={restaurant} dishes={dishes} busy={busy} onAdd={onAdd} quantities={quantities} />
        ))}</div>}
    </section>
  </main>;
}
