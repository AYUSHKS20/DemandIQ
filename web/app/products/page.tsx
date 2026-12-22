import type { Metadata } from "next";
import { ProductClasses } from "@/components/ProductClasses";

export const metadata: Metadata = { title: "Product analytics" };

export default function Page() {
  return <ProductClasses />;
}
