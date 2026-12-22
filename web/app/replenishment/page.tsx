import type { Metadata } from "next";
import { Replenishment } from "@/components/Replenishment";

export const metadata: Metadata = { title: "Replenishment center" };

export default function Page() {
  return <Replenishment />;
}
