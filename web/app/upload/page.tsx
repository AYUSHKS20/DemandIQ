import type { Metadata } from "next";
import { Workspace } from "@/components/Workspace";
import { API_URL } from "@/lib/workspace";

export const metadata: Metadata = { title: API_URL ? "Data workspace" : "Check your data" };

export default function Page() {
  return <Workspace />;
}
