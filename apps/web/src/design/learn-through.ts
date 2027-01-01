/** "You'll learn through…" hints on versus cards (design review, Akul 2026-12-24). They name
 * the everyday parts of a kind of hobby, never a concept mapping: mappings are shown only once
 * verified (FR-HOB-7). When a hobby's cited schema reaches the web, its own elements replace
 * these. */
const BY_CATEGORY: Record<string, string> = {
  tv_film: "plots, characters and episodes",
  anime_manga: "story arcs, characters and rivalries",
  sports: "matches, tactics and scoring",
  music: "rhythm, notes and practice",
  games: "levels, rules and strategy",
  books_stories: "plots, characters and worlds",
  cooking_food: "recipes, timing and ingredients",
  fitness_outdoors: "training, pace and routes",
  art_craft: "materials, techniques and patterns",
  tech_making: "builds, parts and fixing what breaks",
  science_nature: "observations and experiments",
  something_else: "the parts of it you know best",
};

export function learnThrough(category: string | undefined): string {
  return (category && Object.hasOwn(BY_CATEGORY, category) ? BY_CATEGORY[category] : BY_CATEGORY.something_else)!;
}
