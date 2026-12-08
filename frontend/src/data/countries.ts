export const FALLBACK_COUNTRIES: { code: string; name: string; count: number }[] = [
  ["AR", "Argentina"], ["AU", "Australia"], ["BR", "Brazil"], ["CA", "Canada"], ["CN", "China"],
  ["DK", "Denmark"], ["EG", "Egypt"], ["FR", "France"], ["DE", "Germany"], ["GR", "Greece"],
  ["IN", "India"], ["IR", "Iran"], ["IT", "Italy"], ["JP", "Japan"], ["MX", "Mexico"],
  ["NL", "Netherlands"], ["PL", "Poland"], ["RU", "Russia"], ["KR", "South Korea"], ["ES", "Spain"],
  ["SE", "Sweden"], ["TR", "Turkey"], ["GB", "United Kingdom"], ["US", "United States of America"],
].map(([code, name]) => ({ code, name, count: 0 }));