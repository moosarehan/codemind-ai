import type { NextRequest } from "next/server";
import { logout } from "@/lib/api/auth-routes";

export const dynamic = "force-dynamic";
export const POST = (req: NextRequest) => logout(req);
