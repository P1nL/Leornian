import { handleLocal } from "@/leornian/local-server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type Context = { params: Promise<{ parts: string[] }> };
async function handle(request: Request, context: Context) {
  return handleLocal(request, (await context.params).parts);
}
export { handle as GET, handle as POST, handle as PUT, handle as PATCH, handle as DELETE };
