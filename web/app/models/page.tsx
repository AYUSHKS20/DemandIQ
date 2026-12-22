import type { Metadata } from "next";
import { ModelLab } from "@/components/ModelLab";

export const metadata: Metadata = { title: "Model laboratory" };

export default function Page() {
  return <ModelLab />;
}
