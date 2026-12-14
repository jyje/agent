import { computed, inject, type ComputedRef, type InjectionKey } from "vue";
import { copy, type Copy } from "@workbench/design-tokens/locale";

export const workbenchCopy: InjectionKey<ComputedRef<Copy>> = Symbol("workbenchCopy");
export const useCopy = () => inject(workbenchCopy, computed(() => copy("en", "vue")));
