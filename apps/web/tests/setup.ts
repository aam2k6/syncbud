import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import { resetProfileCache } from "@/lib/profile-store";

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  resetProfileCache();
});
