import { type FormEvent, useId, useState } from "react";
import { useAuth } from "../../state/useAuth";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { Input } from "../ui/input";

/** Email and password, used by the sign-in page and by pages that need an account. */
export function SignInForm({ idPrefix, submitLabel, onDone }: { idPrefix?: string; submitLabel: string; onDone?: () => void }) {
  const { login, error, clearError } = useAuth();
  const auto = useId();
  const prefix = idPrefix ?? auto;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!email || !password || busy) return;
    setBusy(true);
    try {
      await login(email, password);
      onDone?.();
    } catch {
      // The auth context holds the error; it is shown above the fields.
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div className="flex flex-col gap-1.5">
        <label htmlFor={`${prefix}-email`} className="text-sm font-semibold">
          Email
        </label>
        <Input
          id={`${prefix}-email`}
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (error) clearError();
          }}
          className="h-11"
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <div className="flex items-baseline justify-between">
          <label htmlFor={`${prefix}-password`} className="text-sm font-semibold">
            Password
          </label>
          <button type="button" aria-pressed={show} onClick={() => setShow(!show)} className="text-sm text-text-muted underline hover:text-text">
            {show ? "Hide password" : "Show password"}
          </button>
        </div>
        <Input
          id={`${prefix}-password`}
          type={show ? "text" : "password"}
          required
          autoComplete="current-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            if (error) clearError();
          }}
          className="h-11"
        />
      </div>
      <Button type="submit" variant="primary" size="lg" disabled={busy} className="w-full">
        {busy ? "Signing in..." : submitLabel}
      </Button>
    </form>
  );
}
