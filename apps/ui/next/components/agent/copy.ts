"use client";

import { createContext, useContext } from "react";
import { copy } from "@workbench/design-tokens/locale";

export const WorkbenchCopy = createContext(copy("en", "next"));
export const useCopy = () => useContext(WorkbenchCopy);
