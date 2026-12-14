import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown, linkifyCitations } from "@/features/chat/Markdown";
import { isGitHubUrl, safeHref, safeNext } from "@/lib/security/safe-url";

describe("safe URLs", () => {
  it("allows http(s), mailto, in-page and same-app paths", () => {
    expect(safeHref("https://github.com/a/b")).toBe("https://github.com/a/b");
    expect(safeHref("mailto:x@example.com")).toBe("mailto:x@example.com");
    expect(safeHref("#cite-1")).toBe("#cite-1");
    expect(safeHref("/explorer?repo=1")).toBe("/explorer?repo=1");
  });
  it("rejects script and data schemes and protocol-relative URLs", () => {
    for (const bad of ["javascript:alert(1)", " JaVaScRiPt:alert(1)", "data:text/html,<script>x</script>", "vbscript:x", "file:///etc/passwd", "//evil.com/x"]) {
      expect(safeHref(bad)).toBeNull();
    }
  });
  it("prevents open redirects after login", () => {
    expect(safeNext("/chat?repo=1")).toBe("/chat?repo=1");
    expect(safeNext("https://evil.com")).toBe("/dashboard");
    expect(safeNext("//evil.com")).toBe("/dashboard");
    expect(safeNext("/\\evil.com")).toBe("/dashboard");
  });
  it("only treats https://github.com as GitHub", () => {
    expect(isGitHubUrl("https://github.com/o/r/blob/sha/f.py")).toBe(true);
    expect(isGitHubUrl("https://github.com.evil.io/x")).toBe(false);
    expect(isGitHubUrl("http://github.com/x")).toBe(false);
  });
});

describe("safe Markdown rendering (XSS)", () => {
  const html = (md: string) => render(<Markdown text={md} />).container.innerHTML;

  it("never renders raw HTML from model or repository text", () => {
    const out = html('Hello <script>window.__x=1</script><img src=x onerror="window.__y=1"><iframe src="https://evil"></iframe>');
    expect(out).not.toContain("<script");
    expect(out).not.toContain("<img");
    expect(out).not.toContain("<iframe");
    expect(out).not.toContain("onerror");
    expect((window as any).__x).toBeUndefined();
    expect((window as any).__y).toBeUndefined();
  });
  it("strips javascript: links and does not render markdown images", () => {
    const { container } = render(<Markdown text={"[click](javascript:alert(1)) ![x](https://evil/x.png)"} />);
    expect(container.querySelector("a")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("click");
  });
  it("opens safe external links in a new tab without opener", () => {
    const a = render(<Markdown text="[docs](https://example.com)" />).container.querySelector("a")!;
    expect(a.getAttribute("rel")).toContain("noopener");
    expect(a.getAttribute("target")).toBe("_blank");
  });
  it("renders code blocks with a copy button", () => {
    const { getByLabelText } = render(<Markdown text={"```python\nprint('x')\n```"} />);
    expect(getByLabelText("Copy code")).toBeInTheDocument();
  });
});

describe("citation markers", () => {
  it("links only existing citation numbers and never inside code", () => {
    const md = linkifyCitations("See [1] and [9]. `arr[1]`\n```\nx[1]\n```", new Set([1]));
    expect(md).toContain("[\\[1\\]](#cite-1)");
    expect(md).toContain("[9]");
    expect(md).toContain("`arr[1]`");
    expect(md).toContain("x[1]");
  });
  it("renders citation buttons with accessible names", () => {
    const { getByRole } = render(<Markdown text="Login verifies the hash [1]." citationNumbers={[1]} />);
    expect(getByRole("button", { name: "Open citation 1" })).toBeInTheDocument();
  });
});
