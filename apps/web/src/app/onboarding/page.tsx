"use client";

import { Header } from "@/components/Header";
import { ONBOARDING_CAP } from "@/lib/profile-store";
import { OnboardingFlow } from "@/onboarding/OnboardingFlow";

export default function OnboardingPage() {
  return (
    <>
      <Header addCap={ONBOARDING_CAP} />
      <OnboardingFlow />
    </>
  );
}
