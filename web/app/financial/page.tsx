import type { Metadata } from "next";
import { Financial } from "@/components/Financial";

export const metadata: Metadata = { title: "Policy costs" };

export default function Page() {
  return <Financial />;
}
