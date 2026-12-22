import type { Metadata } from "next";
import { Forecasting } from "@/components/Forecasting";

export const metadata: Metadata = { title: "Demand forecasting" };

export default function Page() {
  return <Forecasting />;
}
