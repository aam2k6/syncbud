// Onboarding category ids and their display labels (data/seeds/hobby_seeds.src.yaml). The
// API sends the id; the UI shows the label as the first step of a hobby's path.
export const CATEGORY_LABELS: Record<string, string> = {
  tv_film: "TV and film",
  anime_manga: "Anime and manga",
  sports: "Sports",
  music: "Music",
  games: "Games",
  books_stories: "Books and stories",
  cooking_food: "Cooking and food",
  fitness_outdoors: "Fitness and outdoors",
  art_craft: "Art and craft",
  tech_making: "Tech and making",
  science_nature: "Science and nature",
  something_else: "Something else",
};

const IDS = Object.fromEntries(Object.entries(CATEGORY_LABELS).map(([id, label]) => [label, id]));

export const categoryLabel = (id: string | undefined) =>
  (id !== undefined && Object.hasOwn(CATEGORY_LABELS, id) ? CATEGORY_LABELS[id] : undefined) ?? "Something else";
export const categoryId = (label: string) => (Object.hasOwn(IDS, label) ? IDS[label] : undefined) ?? "something_else";
