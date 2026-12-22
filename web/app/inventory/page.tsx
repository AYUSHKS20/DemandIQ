import type { Metadata } from "next";
import { InventoryRisk } from "@/components/InventoryRisk";

export const metadata: Metadata = { title: "Stock risk" };

export default function Page() {
  return <InventoryRisk />;
}
