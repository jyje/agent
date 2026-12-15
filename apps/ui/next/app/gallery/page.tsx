import type { Metadata } from "next";
import { Workbench } from "@/components/agent/workbench";

export const metadata: Metadata = { title: "Gallery | Agent Orbit" };

export default function GalleryPage() {
  return <Workbench initialView="gallery" />;
}
