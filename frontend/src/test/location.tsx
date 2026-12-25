import { useLocation } from 'react-router';

/** Renders the current location as text (query string in `data-search`), so tests can assert where navigation ended up. */
export function LocationProbe() {
  const location = useLocation();
  return (
    <output data-testid="location" data-search={location.search} data-state={JSON.stringify(location.state ?? null)}>
      {location.pathname}
    </output>
  );
}
