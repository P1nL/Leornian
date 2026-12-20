import { notFound, redirect } from "next/navigation";
import { StudyToolkit } from "@/leornian/Programming";
import { isCourseView } from "@/leornian/pane-route";

export default async function ProgrammingPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (section === "connections") redirect("/settings/connections");
  if (section === "toolkit") return <StudyToolkit />;
  if (isCourseView(section)) return null; // The programming layout owns the shared course frame.
  notFound();
}
