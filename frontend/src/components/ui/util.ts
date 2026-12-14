export { cn } from "@/lib/utils";
export const errorMessageSafe = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
