"use client";

import type { OnboardingCategoriesType } from "@syncbud/schemas";
import { useEffect, useState } from "react";
import { getCategories } from "./api";

type Categories = OnboardingCategoriesType["categories"];
let cached: Promise<Categories> | null = null;

export function useCategories(): Categories | null {
  const [cats, setCats] = useState<Categories | null>(null);
  useEffect(() => {
    cached ??= getCategories().then((r) => r.categories);
    let live = true;
    cached.then((c) => live && setCats(c)).catch(() => (cached = null));
    return () => {
      live = false;
    };
  }, []);
  return cats;
}
