import type { UserUsage } from "@contracts/types";
import { type ComponentProps, type ReactNode, useEffect, useState } from "react";
import { api } from "../../api/client";
import { useAuth } from "../../state/useAuth";
import { AccountUsage, roleLabel } from "./AccountUsage";
import { AppHeader } from "../layout/AppHeader";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Input } from "../ui/input";
import { formatDate } from "../../lib/format";
import { AuthLayout } from "../auth/AuthLayout";
import { SignInForm } from "../auth/SignInForm";

export function AccountPage() {
  const { user, updateProfile, deleteAccount, loading } = useAuth();

  const [displayName, setDisplayName] = useState(user?.display_name ?? "");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // The user loads asynchronously, so the initial state above is empty after a reload: fill the
  // field once the name is known, and again if it changes (for example after a save).
  const savedName = user?.display_name;
  useEffect(() => {
    if (savedName !== undefined) setDisplayName(savedName);
  }, [savedName]);

  const [usage, setUsage] = useState<UserUsage | null>(null);
  const [usageError, setUsageError] = useState<string | null>(null);
  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    api
      .usage()
      .then((u) => !cancelled && setUsage(u))
      .catch((e: unknown) => !cancelled && setUsageError(e instanceof Error ? e.message : String(e)));
    return () => {
      cancelled = true;
    };
  }, [user]);

  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSuccessMsg(null);
    setErrorMsg(null);

    if (!displayName.trim()) {
      setErrorMsg("Display name cannot be empty.");
      return;
    }

    if (password && password.length < 6) {
      setErrorMsg("New password must be at least 6 characters.");
      return;
    }

    if (password && password !== confirmPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }

    setSaving(true);
    try {
      await updateProfile({
        display_name: displayName.trim(),
        password: password ? password : undefined,
      });
      setSuccessMsg("Account details updated successfully.");
      setPassword("");
      setConfirmPassword("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update profile.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteAccount = async () => {
    if (deleteConfirmText !== "DELETE") {
      setErrorMsg("Type DELETE to confirm.");
      return;
    }
    setDeleting(true);
    try {
      await deleteAccount();
      // deleteAccount redirects to #/
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to delete account.");
      setDeleting(false);
      setDeleteModalOpen(false);
    }
  };

  if (!user) {
    return (
      <AuthLayout title="Account" intro={loading ? "Loading your account..." : "Sign in to see your account."}>
        {loading ? null : <SignInForm idPrefix="account-login" submitLabel="Sign in" />}
      </AuthLayout>
    );
  }

  const facts: Array<[string, ReactNode]> = [
    ["Email", <span key="e" className="break-all">{user.email}</span>],
    [
      "Role",
      user.role === "admin" ? (
        <span key="r">
          {roleLabel(user.role)}.{" "}
          <a href="#/admin" className="text-brand underline">
            Open the admin console
          </a>
        </span>
      ) : (
        roleLabel(user.role)
      ),
    ],
    ["Member since", formatDate(user.created_at)],
    ["Account id", <span key="i" className="mono break-all">{user.id}</span>],
  ];

  return (
    <div className="flex min-h-screen flex-col bg-bg text-text">
      <AppHeader />
      <main className="mx-auto w-full max-w-2xl flex-1 px-4 pb-20 pt-10 sm:px-6">
        <h1 className="text-3xl font-bold tracking-tight">Account</h1>
        <div className="mt-6 flex flex-col gap-3 empty:hidden">
          {successMsg ? <Banner tone="ok">{successMsg}</Banner> : null}
          {errorMsg ? <Banner tone="bad">{errorMsg}</Banner> : null}
        </div>

        <dl className="mt-6 divide-y divide-border-hairline border-y border-border-hairline">
          {facts.map(([k, v]) => (
            <div key={k} className="grid gap-x-4 py-3 sm:grid-cols-[10rem_minmax(0,1fr)]">
              <dt className="text-text-muted">{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>

        <div className="mt-12">
          <AccountUsage usage={usage} error={usageError} />
        </div>

        <section aria-labelledby="details-h" className="mt-12">
          <h2 id="details-h" className="text-xl font-semibold">
            Name and password
          </h2>
          <form onSubmit={handleUpdate} className="mt-4 flex max-w-md flex-col gap-5">
            <Field id="displayNameInput" label="Name" value={displayName} onChange={setDisplayName} required autoComplete="name" />
            <Field
              id="newPasswordInput"
              label="New password"
              type="password"
              value={password}
              onChange={setPassword}
              autoComplete="new-password"
              hint="At least 6 characters. Leave empty to keep the current one."
            />
            {password ? (
              <Field
                id="confirmPasswordInput"
                label="New password again"
                type="password"
                value={confirmPassword}
                onChange={setConfirmPassword}
                autoComplete="new-password"
              />
            ) : null}
            <Button type="submit" variant="primary" disabled={saving} className="self-start">
              {saving ? "Saving..." : "Save changes"}
            </Button>
          </form>
        </section>

        <section aria-labelledby="leave-h" className="mt-12 border-t border-border-hairline pt-8">
          <h2 id="leave-h" className="text-xl font-semibold">
            Delete account
          </h2>
          <p className="mt-2 max-w-[60ch] text-text-muted">
            Deletes your account, signs you out everywhere and removes your identity from your saved runs. This cannot be undone.
          </p>
          <Button variant="danger" className="mt-4" onClick={() => setDeleteModalOpen(true)}>
            Delete my account
          </Button>
        </section>
      </main>

      <Dialog isOpen={deleteModalOpen} onClose={() => setDeleteModalOpen(false)} title="Delete your account?">
        <div className="flex max-w-md flex-col gap-5">
          <p>Your account and sign-ins are deleted, and your past runs are closed to everyone but an administrator. This cannot be undone.</p>
          <Field id="confirmDeleteField" label="Type DELETE to confirm" value={deleteConfirmText} onChange={setDeleteConfirmText} autoComplete="off" />
          <div className="flex justify-end gap-3">
            <Button onClick={() => setDeleteModalOpen(false)}>Keep account</Button>
            <Button variant="danger" disabled={deleteConfirmText !== "DELETE" || deleting} onClick={handleDeleteAccount}>
              {deleting ? "Deleting..." : "Delete my account"}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}

function Field({
  id,
  label,
  hint,
  value,
  onChange,
  ...rest
}: { id: string; label: string; hint?: string; value: string; onChange: (v: string) => void } & Omit<ComponentProps<"input">, "onChange" | "value" | "id">) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      <Input id={id} value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={hint ? `${id}-hint` : undefined} {...rest} />
      {hint ? (
        <p id={`${id}-hint`} className="text-sm text-text-muted">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
