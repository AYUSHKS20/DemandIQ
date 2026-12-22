import type { Metadata } from "next";
import { Upload } from "@/components/Upload";

export const metadata: Metadata = { title: "Check your data" };

export default function Page() {
  return <Upload />;
}
