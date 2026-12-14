"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { ArrowRight, Check, Eye, EyeOff } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { ErrorNote, Input, Label, Notice } from "@/components/ui/primitives";
import { fadeUp, staggerContainer } from "@/config/motion";
import { ApiError } from "@/lib/api/client";
import { qk } from "@/lib/api/endpoints";
import { safeNext } from "@/lib/security/safe-url";
import { useUiStore } from "@/stores/ui-store";
import { login, register } from "./use-auth";

const loginSchema = z.object({
  email: z.string().trim().min(1, "Enter your email").email("Enter a valid email address"),
  password: z.string().min(1, "Enter your password"),
});
// Mirrors the FastAPI RegisterIn validators (length 10–256, letters and digits).
const registerSchema = z.object({
  display_name: z.string().trim().min(1, "Enter a display name").max(120),
  email: z.string().trim().min(1, "Enter your email").email("Enter a valid email address").max(320),
  password: z.string().min(10, "Use at least 10 characters").max(256)
    .refine((v) => /[A-Za-z]/.test(v) && /\d/.test(v), "Include both letters and digits"),
  invite_code: z.string().trim().max(200).optional(),
});

type LoginValues = z.infer<typeof loginSchema>;
type RegisterValues = z.infer<typeof registerSchema>;

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const setUi = useUiStore((s) => s.set);
  const [showPw, setShowPw] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const isLogin = mode === "login";
  const form = useForm<RegisterValues>({
    resolver: zodResolver((isLogin ? loginSchema : registerSchema) as typeof registerSchema),
    defaultValues: { display_name: "", email: "", password: "", invite_code: "" },
    mode: "onTouched",
  });
  const { register: field, handleSubmit, formState } = form;
  const errors = formState.errors;

  const onSubmit = handleSubmit(async (v) => {
    setServerError(null);
    try {
      const res = isLogin ? await login(v.email, v.password) : await register(v.display_name, v.email, v.password, v.invite_code || undefined);
      // Only after the backend confirmed the credentials.
      qc.clear();
      qc.setQueryData(qk.me, res.user);
      if (res.default_workspace_id) setUi({ workspaceId: res.default_workspace_id });
      setSuccess(true);
      router.replace(safeNext(params.get("next")));
      router.refresh();
    } catch (e) {
      const msg = e instanceof ApiError
        ? e.status === 401 ? "Incorrect email or password." : e.status === 429 ? "Too many attempts. Wait a minute and try again."
          : e.status === 403 && !isLogin ? `${e.message}. Ask the person who runs this server for an invite code.` : e.message
        : "Could not reach CodeMind. Check that the API is running.";
      setServerError(msg);
    }
  });

  return (
    <motion.div variants={staggerContainer(0.06)} initial="hidden" animate="show">
      <motion.h1 variants={fadeUp} className="text-2xl font-semibold tracking-tight">
        {isLogin ? "Welcome back" : "Create your account"}
      </motion.h1>
      <motion.p variants={fadeUp} className="mt-2 text-sm text-fg-2">
        {isLogin
          ? "Sign in to explore your repositories with evidence-backed, self-verifying answers."
          : "Import a repository, index it, and ask questions that come back with real citations."}
      </motion.p>
      {params.get("expired") && <motion.div variants={fadeUp} className="mt-4"><Notice tone="warning">Your session ended. Sign in again to continue.</Notice></motion.div>}

      <form onSubmit={onSubmit} noValidate className="mt-7 space-y-4" aria-describedby={serverError ? "auth-error" : undefined}>
        {!isLogin && (
          <motion.div variants={fadeUp}>
            <Label htmlFor="display_name">Display name</Label>
            <Input id="display_name" autoComplete="name" aria-invalid={!!errors.display_name} aria-describedby={errors.display_name ? "dn-err" : undefined} {...field("display_name")} />
            {errors.display_name && <p id="dn-err" className="mt-1 text-xs text-danger-text">{errors.display_name.message}</p>}
          </motion.div>
        )}
        <motion.div variants={fadeUp}>
          <Label htmlFor="email">Email</Label>
          <Input id="email" type="email" autoComplete="email" inputMode="email" aria-invalid={!!errors.email}
            aria-describedby={errors.email ? "email-err" : undefined} {...field("email")} />
          {errors.email && <p id="email-err" className="mt-1 text-xs text-danger-text">{errors.email.message}</p>}
        </motion.div>
        <motion.div variants={fadeUp}>
          <Label htmlFor="password">Password</Label>
          <div className="relative">
            <Input id="password" type={showPw ? "text" : "password"} autoComplete={isLogin ? "current-password" : "new-password"}
              className="pr-10" aria-invalid={!!errors.password} aria-describedby={errors.password ? "pw-err" : isLogin ? undefined : "pw-hint"} {...field("password")} />
            <button type="button" onClick={() => setShowPw((s) => !s)} aria-label={showPw ? "Hide password" : "Show password"} aria-pressed={showPw}
              className="absolute right-1.5 top-1/2 grid size-7 -translate-y-1/2 place-items-center rounded-md text-muted hover:text-fg">
              {showPw ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
            </button>
          </div>
          {errors.password ? <p id="pw-err" className="mt-1 text-xs text-danger-text">{errors.password.message}</p>
            : !isLogin && <p id="pw-hint" className="mt-1 text-xs text-muted">At least 10 characters with letters and digits.</p>}
        </motion.div>
        {!isLogin && (
          <motion.div variants={fadeUp}>
            <Label htmlFor="invite_code">Invite code <span className="font-normal text-muted">(if this server requires one)</span></Label>
            <Input id="invite_code" autoComplete="off" spellCheck={false} aria-describedby="invite-hint" {...field("invite_code")} />
            <p id="invite-hint" className="mt-1 text-xs text-muted">Leave empty unless you were given a code.</p>
          </motion.div>
        )}

        {serverError && (
          <motion.div initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: [0, -4, 4, -2, 0] }} transition={{ duration: 0.35 }} id="auth-error">
            <ErrorNote>{serverError}</ErrorNote>
          </motion.div>
        )}

        <motion.div variants={fadeUp}>
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={formState.isSubmitting} disabled={success}>
            {success ? <><Check className="size-4" /> Signed in</> : formState.isSubmitting ? (isLogin ? "Signing in…" : "Creating account…") : <>{isLogin ? "Sign in" : "Register"} <ArrowRight className="size-4" /></>}
          </Button>
        </motion.div>
      </form>

      <motion.p variants={fadeUp} className="mt-6 text-sm text-fg-2">
        {isLogin ? <>No account? <Link className="font-medium text-violet-text hover:underline" href="/register">Register</Link></>
          : <>Have an account? <Link className="font-medium text-violet-text hover:underline" href="/login">Sign in</Link></>}
      </motion.p>
      <motion.p variants={fadeUp} className="mt-2 text-xs text-muted">
        Password recovery is not available: the CodeMind backend has no password-reset endpoint. Ask an administrator.
      </motion.p>
    </motion.div>
  );
}
