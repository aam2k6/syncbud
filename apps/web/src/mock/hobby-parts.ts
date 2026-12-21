// MOCK L2 "favourite part" chips for the M0 shells. Real chips come from the
// hobby's Interest Graph children in M2 (FR-HOB-4).
const PARTS: Record<string, string[]> = {
  tv_film: ["A favourite season", "A favourite character", "Behind the scenes"],
  anime_manga: ["A favourite arc", "A favourite character", "The art style"],
  sports: ["A position", "A famous match", "Training"],
  music: ["A genre", "An instrument", "Live performance"],
  games: ["Ranked play", "Speedrunning", "Story mode"],
  books_stories: ["A favourite book", "A character", "World-building"],
  cooking_food: ["A cuisine", "Technique", "Baking science"],
  fitness_outdoors: ["Technique", "Competitions", "Gear"],
  art_craft: ["Technique", "Materials", "A style"],
  tech_making: ["Electronics", "Design", "A project"],
  science_nature: ["Field trips", "A species", "Equipment"],
  something_else: ["The basics", "Advanced", "Community"],
};

export const partsFor = (category: string): string[] => PARTS[category] ?? PARTS.something_else ?? [];
