"use client";
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type SceneQuality = "auto" | "low" | "medium" | "high";
export type MotionPref = "system" | "full" | "reduced";

/**
 * Non-sensitive UI preferences only (layout, motion, 3D quality, last selected ids). Never repository content,
 * messages or credentials. Cleared on logout together with all browser storage (Clear-Site-Data).
 */
interface UiState {
  sidebarCollapsed: boolean;
  evidencePanelOpen: boolean;
  motion: MotionPref;
  sceneQuality: SceneQuality;
  show3d: boolean;
  workspaceId: string | null;
  repositoryId: string | null;
  set: (patch: Partial<Omit<UiState, "set">>) => void;
}

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      evidencePanelOpen: true,
      motion: "system",
      sceneQuality: "auto",
      show3d: true,
      workspaceId: null,
      repositoryId: null,
      set: (patch) => set(patch),
    }),
    { name: "codemind.ui", version: 1 },
  ),
);
