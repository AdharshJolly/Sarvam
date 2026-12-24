import { useEffect, useState, type FormEvent } from "react";
import { api } from "../../api/client";
import { useAuth } from "../../state/useAuth";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { Input } from "../ui/input";
import { AuthLayout } from "./AuthLayout";
import { goAfterAuth } from "./SignInPage";

export function RegisterPage() {
  const { user, register, error, clearError } = useAuth();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [closed, setClosed] = useState(false);

  useEffect(() => {
    // Unknown means open: the server decides again when the form is sent.
    api.health().then((h) => setClosed(h.registration_open === false), () => undefined);
  }, []);

  useEffect(() => {
    if (user) goAfterAuth();
  }, [user]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setLocalError(null);
    if (!email || !password || !displayName || submitting) return;
    if (password.length < 6) {
      setLocalError("Password must be at least 6 characters");
      return;
    }
    if (password !== confirmPassword) {
      setLocalError("Passwords do not match");
      return;
    }
    setSubmitting(true);
    try {
      await register(email, password, displayName);
      goAfterAuth();
    } catch {
      // error is set in auth context
    } finally {
      setSubmitting(false);
    }
  }

  const activeError = localError || error;

  const fields = [
    { id: "register-name", label: "Name", type: "text", auto: "name", value: displayName, set: setDisplayName, hint: null },
    { id: "register-email", label: "Email", type: "email", auto: "email", value: email, set: setEmail, hint: null },
    { id: "register-password", label: "Password", type: "password", auto: "new-password", value: password, set: setPassword, hint: "At least 6 characters." },
    { id: "register-confirm", label: "Password again", type: "password", auto: "new-password", value: confirmPassword, set: setConfirmPassword, hint: null },
  ] as const;

  return (
    <AuthLayout
      title="Create an account"
      intro="Your research runs, their evidence and their reports are kept with it."
      footer={
        <>
          Already have an account?{" "}
          <a href="#/signin" className="font-semibold text-brand underline">
            Sign in
          </a>
        </>
      }
    >
      {closed ? (
        <div className="mb-5">
          <Banner tone="info">New accounts are closed on this server. Ask the person who runs it for one.</Banner>
        </div>
      ) : null}
      <form onSubmit={handleSubmit} className="flex flex-col gap-5">
        {activeError ? <Banner tone="bad">{activeError}</Banner> : null}
        {fields.map((f) => (
          <div key={f.id} className="flex flex-col gap-1.5">
            <label htmlFor={f.id} className="text-sm font-semibold">
              {f.label}
            </label>
            <Input
              id={f.id}
              type={f.type === "password" && showPassword ? "text" : f.type}
              required
              autoComplete={f.auto}
              value={f.value}
              aria-describedby={f.hint ? `${f.id}-hint` : undefined}
              onChange={(e) => {
                f.set(e.target.value);
                setLocalError(null);
                if (error) clearError();
              }}
              className="h-11"
            />
            {f.hint ? (
              <p id={`${f.id}-hint`} className="text-sm text-text-muted">
                {f.hint}
              </p>
            ) : null}
          </div>
        ))}
        <label className="flex cursor-pointer items-center gap-2.5 text-sm">
          <input type="checkbox" className="accent-brand" checked={showPassword} onChange={(e) => setShowPassword(e.target.checked)} />
          Show passwords
        </label>
        <Button type="submit" variant="primary" size="lg" disabled={submitting} className="w-full">
          {submitting ? "Creating account..." : "Create account"}
        </Button>
      </form>
    </AuthLayout>
  );
}
