import type { Metadata } from "next";
import { Workbench } from "@/components/agent/workbench";

export const metadata: Metadata = { title: "Gallery | jyje/agent" };

export default function GalleryPage() {
  return <Workbench initialView="gallery" />;
}
