import { PageStage } from "@/leornian/PageStage";
export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <PageStage standalone><div className="min-h-screen flex items-center justify-center bg-[var(--background)]">
      {children}
    </div></PageStage>
  );
}
