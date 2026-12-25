import { shallowRef, watchEffect } from "vue";
import { effect, getValue, type ComponentNode, type Signal } from "@a2ui/web_core";

// A binding as the node resolver hands it to a renderer: a snapshot, plus a setter when it is writable.
export type Binding<T = unknown> = { value: T; set?: (value: T) => void };
export type NodeProps = Record<string, unknown>;

// Follows a web_core signal as a Vue ref. A node publishes a new props object whenever a bound value changes.
export function useNodeProps(node: () => ComponentNode) {
  const props = shallowRef<NodeProps>({});
  watchEffect(onCleanup => {
    const current = node();
    onCleanup(effect(() => { props.value = getValue(current.props) as NodeProps; }));
  });
  return props;
}

export function useRoot(rootNode: () => Signal<ComponentNode | undefined>) {
  const root = shallowRef<ComponentNode>();
  watchEffect(onCleanup => {
    const signal = rootNode();
    onCleanup(effect(() => { root.value = getValue(signal); }));
  });
  return root;
}

export function bound<T>(value: unknown, fallback: T): T {
  const snapshot = (value as Binding<T> | undefined)?.value;
  return snapshot === undefined || snapshot === null ? fallback : snapshot;
}

export function children(value: unknown): ComponentNode[] {
  return Array.isArray(value) ? value : [];
}

export function child(value: unknown): ComponentNode | undefined {
  return value && typeof value === "object" && "componentId" in value ? value as ComponentNode : undefined;
}

// An agent writes the URL, so only show web images and inline image data.
export function safeImageUrl(url: string) {
  return /^(https?:\/\/|data:image\/(png|jpe?g|gif|webp);)/i.test(url) || url.startsWith("/") ? url : "";
}

// Components of the basic catalog that this renderer draws. The rest show a note instead of nothing.
export const drawn = new Set([
  "Text", "Image", "Row", "Column", "List", "Card", "Divider", "Button", "TextField", "CheckBox", "ChoicePicker", "Slider",
]);

export const justify: Record<string, string> = {
  start: "flex-start", center: "center", end: "flex-end", stretch: "stretch",
  spaceBetween: "space-between", spaceAround: "space-around", spaceEvenly: "space-evenly",
};
export const align: Record<string, string> = { start: "flex-start", center: "center", end: "flex-end", stretch: "stretch" };
