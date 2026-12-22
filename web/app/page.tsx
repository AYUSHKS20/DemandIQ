import { Overview } from "@/components/Overview";
import { Sidebar } from "@/components/Sidebar";

export default function Page() {
  return (
    <div className="shell">
      <Sidebar />
      <main>
        <Overview />
      </main>
    </div>
  );
}
