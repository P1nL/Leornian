import { PageStage } from "@/leornian/PageStage";
export default function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <PageStage standalone>{children}</PageStage>;
}
