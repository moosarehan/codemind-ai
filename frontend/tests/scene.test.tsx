import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NeuralCore } from "@/components/three/NeuralCore";
import { SceneFallback } from "@/components/three/SceneFallback";
import { useUiStore } from "@/stores/ui-store";

describe("Neural Core fallbacks", () => {
  it("renders the static fallback when WebGL is unavailable (jsdom has no WebGL)", async () => {
    render(<NeuralCore labels={false} />);
    const fb = await screen.findByTestId("scene-fallback");
    expect(fb).toHaveAttribute("aria-hidden", "true");
    expect(["no-webgl", "loading"]).toContain(fb.getAttribute("data-reason"));
    expect(screen.queryByTestId("three-scene")).toBeNull();
  });
  it("uses the fallback when the user chose reduced motion", async () => {
    useUiStore.getState().set({ motion: "reduced" });
    render(<NeuralCore labels={false} />);
    expect(await screen.findByTestId("scene-fallback")).toBeInTheDocument();
    useUiStore.getState().set({ motion: "system" });
  });
  it("labels the conceptual Self-RAG animation as not live computation", async () => {
    render(<NeuralCore story="selfrag" labels={false} caption />);
    expect(await screen.findByText(/not live computation/i)).toBeInTheDocument();
  });
  it("fallback SVG is decorative and contains no script", () => {
    const { container } = render(<SceneFallback reason="context-lost" />);
    expect(container.querySelector("script")).toBeNull();
    expect(container.firstElementChild).toHaveAttribute("data-reason", "context-lost");
  });
});
