import { SessionPage } from "@/features/session/session-page";
import { previewEnabled } from "@/lib/preview";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  if (previewEnabled(query.preview)) {
    const { WorkspacePreview } = await import("@/preview/screens");
    return <WorkspacePreview />;
  }
  return (
    <SessionPage
      page="workspace"
      mapEnabled={
        process.env.AMAP_MAP_ENABLED === "1" &&
        !!process.env.AMAP_JS_SECURITY_CODE &&
        !!process.env.NEXT_PUBLIC_AMAP_JS_API_KEY
      }
    />
  );
}
