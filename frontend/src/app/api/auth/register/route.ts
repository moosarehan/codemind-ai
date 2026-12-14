import type { NextRequest } from "next/server";
import { authenticate } from "@/lib/api/auth-routes";

export const dynamic = "force-dynamic";
export const POST = (req: NextRequest) => authenticate(req, "register");
