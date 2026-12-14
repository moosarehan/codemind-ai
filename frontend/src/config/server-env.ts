import "server-only";
import { z } from "zod";

// Server-only configuration, validated once at startup. There are intentionally no NEXT_PUBLIC_ variables.
const schema = z.object({
  CODEMIND_API_URL: z.string().url().default("http://127.0.0.1:8000"),
  CODEMIND_SECURE_COOKIES: z.enum(["true", "false"]).default("false"),
});

const parsed = schema.safeParse(process.env);
if (!parsed.success) {
  throw new Error(`Invalid frontend server environment: ${parsed.error.issues.map((i) => i.path.join(".")).join(", ")}`);
}

export const serverEnv = {
  apiUrl: parsed.data.CODEMIND_API_URL.replace(/\/+$/, ""),
  secureCookies: parsed.data.CODEMIND_SECURE_COOKIES === "true",
};
