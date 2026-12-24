import {
  BookOpen, ChefHat, Clapperboard, Cpu, Gamepad2, Microscope, Mountain, Music, Palette, Shapes, Swords, Trophy,
  type LucideIcon,
} from "lucide-react";

/** Onboarding category icons (Lucide, ISC; listed on the attributions page). */
const ICONS: Record<string, LucideIcon> = {
  tv_film: Clapperboard,
  anime_manga: Swords,
  sports: Trophy,
  music: Music,
  games: Gamepad2,
  books_stories: BookOpen,
  cooking_food: ChefHat,
  fitness_outdoors: Mountain,
  art_craft: Palette,
  tech_making: Cpu,
  science_nature: Microscope,
  something_else: Shapes,
};

export function categoryIcon(id: string): LucideIcon {
  return Object.hasOwn(ICONS, id) ? ICONS[id]! : Shapes;
}
